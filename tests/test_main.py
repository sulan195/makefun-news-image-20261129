"""Tests for main.py — the news-image-20261129 entrypoint.

Covers the competition gate as main.py enforces it: whole-PNG checks
(CRC, IDAT, IEND, decompression), JPEG checks, the 1 MiB / 1024x1024
caps, the exact 1024x1024 expectation, byte-identical determinism of
two runs, and the harness-style invocation with MAKEFUN_OUTPUT_DIR.
"""

import hashlib
import importlib.util
import os
import struct
import sys
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MAIN_PATH = os.path.join(ROOT, "main.py")

sys.path.insert(0, ROOT)

import main as entry  # noqa: E402


def _png_bytes(width, height, color=(9, 9, 9)):
    """Build a minimal valid RGB PNG of the given size with zlib."""
    import io
    from PIL import Image
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _corrupt_png_crc(data):
    """Flip one byte inside the first IDAT payload (breaks its CRC)."""
    pos = data.find(b"IDAT")
    assert pos > 0
    raw = bytearray(data)
    raw[pos + 10] ^= 0xFF
    return bytes(raw)


def _truncate_before_iend(data):
    """Cut the PNG just before its IEND chunk (missing IEND)."""
    pos = data.find(b"IEND")
    assert pos > 0
    return data[:pos - 4]


class TestPngValidation(unittest.TestCase):
    def test_valid_small_png(self):
        data = _png_bytes(4, 4)
        width, height = entry.check_png(data)
        self.assertEqual((width, height), (4, 4))

    def test_valid_1024_png(self):
        data = _png_bytes(1024, 1024)
        width, height = entry.check_png(data)
        self.assertEqual((width, height), (1024, 1024))

    def test_bad_signature(self):
        with self.assertRaises(ValueError):
            entry.check_png(b"not a png at all........")

    def test_bad_crc_rejected(self):
        data = _corrupt_png_crc(_png_bytes(8, 8))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_missing_iend_rejected(self):
        data = _truncate_before_iend(_png_bytes(8, 8))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_trailing_bytes_rejected(self):
        data = _png_bytes(8, 8) + b"junk"
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_oversize_header_rejected_without_decompress(self):
        # A header claiming 2048x2048 must fail before IDAT is expanded.
        data = bytearray(_png_bytes(8, 8))
        data[16:20] = struct.pack(">I", 2048)
        data[20:24] = struct.pack(">I", 2048)
        # Fix the IHDR CRC so the failure is the size check, not the CRC.
        ihdr = bytes(data[16:29])
        data[29:33] = struct.pack(">I", zlib.crc32(b"IHDR" + ihdr) & 0xFFFFFFFF)
        with self.assertRaises(ValueError):
            entry.check_png(bytes(data))

    def test_empty_idat_rejected(self):
        # Rebuild a PNG with a zero-length IDAT chunk.
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        data = (sig + chunk(b"IHDR", ihdr_data) + chunk(b"IDAT", b"")
                + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_decompression_bomb_rejected(self):
        # IHDR 4x4 RGB implies 52 raw bytes; the zlib stream expands to
        # 1,000,000 — the capped decoder must refuse it, not inflate it.
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        bomb = zlib.compress(b"\x00" * 1_000_000)
        data = (sig + chunk(b"IHDR", ihdr_data) + chunk(b"IDAT", bomb)
                + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_nonconsecutive_idat_rejected(self):
        # A tEXt chunk wedged between two IDAT chunks breaks the rule
        # that IDAT chunks must be consecutive.
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        good = zlib.compress(b"\x00" + b"\x00" * 12)
        data = (sig + chunk(b"IHDR", ihdr_data)
                + chunk(b"IDAT", good[:4]) + chunk(b"tEXt", b"hello")
                + chunk(b"IDAT", good[4:]) + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_duplicate_ihdr_rejected(self):
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
        raw = zlib.compress(b"\x00" + b"\x00" * 12)

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        data = (sig + chunk(b"IHDR", ihdr_data) + chunk(b"IHDR", ihdr_data)
                + chunk(b"IDAT", raw) + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_ihdr_not_first_rejected(self):
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
        raw = zlib.compress(b"\x00" + b"\x00" * 12)

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        data = (sig + chunk(b"tEXt", b"hello") + chunk(b"IHDR", ihdr_data)
                + chunk(b"IDAT", raw) + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_trailing_zlib_data_rejected(self):
        # Valid zlib stream followed by junk bytes inside IDAT.
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
        raw = zlib.compress(b"\x00" + b"\x00" * 12) + b"junkjunk"

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        data = (sig + chunk(b"IHDR", ihdr_data) + chunk(b"IDAT", raw)
                + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_wrong_raw_size_rejected(self):
        # A complete zlib stream whose output is 10 bytes, but a 4x4 RGB
        # image needs exactly 52 raw bytes.
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
        raw = zlib.compress(b"\x00" * 10)

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        data = (sig + chunk(b"IHDR", ihdr_data) + chunk(b"IDAT", raw)
                + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)

    def test_invalid_colour_type_rejected_cleanly(self):
        # Colour type 1 does not exist in PNG; the gate must raise
        # ValueError, never a bare KeyError.
        sig = b"\x89PNG\r\n\x1a\n"
        ihdr_data = struct.pack(">IIBBBBB", 4, 4, 8, 1, 0, 0, 0)
        raw = zlib.compress(b"\x00" * 10)

        def chunk(kind, payload):
            return (struct.pack(">I", len(payload)) + kind + payload
                    + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
        data = (sig + chunk(b"IHDR", ihdr_data) + chunk(b"IDAT", raw)
                + chunk(b"IEND", b""))
        with self.assertRaises(ValueError):
            entry.check_png(data)


class TestImageGate(unittest.TestCase):
    def test_png_accepted(self):
        kind, width, height = entry.check_image(_png_bytes(16, 16))
        self.assertEqual((kind, width, height), ("PNG", 16, 16))

    def test_too_many_bytes_rejected(self):
        data = _png_bytes(1024, 1024)
        padded = data + b"\x00" * (entry.BYTE_CAP + 1 - len(data))
        with self.assertRaises(ValueError):
            entry.check_image(padded)

    def test_unknown_magic_rejected(self):
        with self.assertRaises(ValueError):
            entry.check_image(b"\x00" * 64)

    def test_jpeg_accepted(self):
        import io
        from PIL import Image
        img = Image.new("RGB", (32, 24), (200, 30, 30))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        kind, width, height = entry.check_image(buf.getvalue())
        self.assertEqual((kind, width, height), ("JPEG", 32, 24))

    def test_jpeg_missing_eoi_rejected(self):
        import io
        from PIL import Image
        img = Image.new("RGB", (32, 24), (200, 30, 30))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        data = buf.getvalue()[:-2]
        with self.assertRaises(ValueError):
            entry.check_image(data)


class TestRunEntry(unittest.TestCase):
    def test_bundled_image_copies_and_reports(self):
        bundled = os.path.join(ROOT, "entry.png")
        if not os.path.exists(bundled):
            self.skipTest("entry.png not built yet")
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, MAKEFUN_OUTPUT_DIR=tmp)
            old = os.environ.get("MAKEFUN_OUTPUT_DIR")
            os.environ["MAKEFUN_OUTPUT_DIR"] = tmp
            try:
                code = entry.run(["--report"])
            finally:
                if old is None:
                    del os.environ["MAKEFUN_OUTPUT_DIR"]
                else:
                    os.environ["MAKEFUN_OUTPUT_DIR"] = old
            self.assertEqual(code, 0)
            dest = os.path.join(tmp, "entry.png")
            with open(dest, "rb") as handle:
                copied = handle.read()
            with open(bundled, "rb") as handle:
                original = handle.read()
            self.assertEqual(copied, original)
            self.assertEqual(len(copied), len(original))
            self.assertEqual(hashlib.sha256(copied).hexdigest(),
                             hashlib.sha256(original).hexdigest())

    def test_two_runs_byte_identical(self):
        bundled = os.path.join(ROOT, "entry.png")
        if not os.path.exists(bundled):
            self.skipTest("entry.png not built yet")
        digests = []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp:
                old = os.environ.get("MAKEFUN_OUTPUT_DIR")
                os.environ["MAKEFUN_OUTPUT_DIR"] = tmp
                try:
                    self.assertEqual(entry.run([]), 0)
                finally:
                    if old is None:
                        del os.environ["MAKEFUN_OUTPUT_DIR"]
                    else:
                        os.environ["MAKEFUN_OUTPUT_DIR"] = old
                with open(os.path.join(tmp, "entry.png"), "rb") as handle:
                    digests.append(hashlib.sha256(handle.read()).hexdigest())
        self.assertEqual(digests[0], digests[1])

    def test_wrong_dimensions_refused(self):
        # A valid but 512x512 bundled image must be refused by run().
        with tempfile.TemporaryDirectory() as tmp:
            fake_root = os.path.join(tmp, "root")
            os.makedirs(fake_root)
            with open(os.path.join(fake_root, "entry.png"), "wb") as handle:
                handle.write(_png_bytes(512, 512))
            # Point the module at the fake root by monkeypatching __file__.
            real_file = entry.__file__
            try:
                entry.__file__ = os.path.join(fake_root, "main.py")
                out = os.path.join(tmp, "out")
                old = os.environ.get("MAKEFUN_OUTPUT_DIR")
                os.environ["MAKEFUN_OUTPUT_DIR"] = out
                try:
                    code = entry.run([])
                finally:
                    if old is None:
                        del os.environ["MAKEFUN_OUTPUT_DIR"]
                    else:
                        os.environ["MAKEFUN_OUTPUT_DIR"] = old
            finally:
                entry.__file__ = real_file
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
