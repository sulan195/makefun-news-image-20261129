#!/usr/bin/env python3
"""Entrypoint for the make.fun news-image-20261129 entry.

Your program writes one image that sums up the world's news of Sunday
29 November 2026 to ``/output/entry.png``.

The entry image is the bundled ``entry.png`` beside this file: a
1024x1024 PNG front page ("THE WORLD — Sunday 29 November 2026", 30
stories, drawn editorial illustrations, no photographs). The page is
composed by ``build_page.py`` (Pillow, run in the build session only;
it is a build-time tool, not part of what runs here) from the session's
own illustration art and story data. The bundled image is a fixed,
deterministic artefact: this program copies it byte for byte to
``$MAKEFUN_OUTPUT_DIR/entry.png`` (default ``/output``) after proving
it satisfies the competition gate — a whole PNG or JPEG, at most
1,048,576 bytes and at most 1024 by 1024 pixels, exactly 1024x1024
here. Two runs write byte-identical output (same SHA-256).

Usage:
    python3 main.py [--report]

Outside the grader: mkdir -p out && MAKEFUN_OUTPUT_DIR=out python3 main.py
"""

import hashlib
import os
import struct
import sys
import zlib

BYTE_CAP = 1_048_576
DIM_CAP = 1024
WANT_WIDTH = 1024
WANT_HEIGHT = 1024

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8"
JPEG_END = b"\xff\xd9"


def digest_hex(data: bytes) -> str:
    """SHA-256 of a byte string, as lowercase hex."""
    return hashlib.sha256(data).hexdigest()


def check_png(data: bytes) -> tuple[int, int]:
    """Return (width, height) of a PNG byte string, or raise ValueError.

    Walks every chunk in order, verifies each chunk CRC, and enforces
    PNG structure: IHDR first and exactly once, IDAT chunks consecutive,
    IEND last with nothing after it. Dimensions come from IHDR; a header
    claiming more than the gate allows is refused before any
    decompression. The IDAT payload is then inflated through a
    decompressor capped at the raw size the IHDR fields imply (plus a
    fixed 7x allowance for interlaced images), and the stream must end
    exactly at the end of the payload — so a hostile header or a
    crafted zlib stream cannot trigger a decompression bomb.
    """
    if len(data) < 8 or data[:8] != PNG_MAGIC:
        raise ValueError("not a PNG (bad signature)")
    offset = 8
    width = height = None
    bit_depth = color_type = interlace = None
    idat_seen = False
    idat_closed = False
    idat_parts: list[bytes] = []
    iend_seen = False
    first_chunk = True
    while offset + 8 <= len(data):
        (length,) = struct.unpack(">I", data[offset:offset + 4])
        kind = data[offset + 4:offset + 8]
        end = offset + 8 + length + 4
        if end > len(data):
            raise ValueError(f"PNG chunk {kind!r} runs past the end")
        body = data[offset + 4:end - 4]
        (crc_want,) = struct.unpack(">I", data[end - 4:end])
        if zlib.crc32(body) & 0xFFFFFFFF != crc_want:
            raise ValueError(f"PNG chunk {kind!r} has a bad CRC")
        if kind == b"IHDR":
            if not first_chunk:
                raise ValueError("PNG IHDR is not the first chunk")
            if width is not None:
                raise ValueError("PNG has a duplicate IHDR chunk")
            if length != 13:
                raise ValueError("PNG IHDR has the wrong length")
            width, height = struct.unpack(">II", body[4:12])
            bit_depth, color_type = body[12], body[13]
            if body[14] != 0 or body[15] != 0:
                raise ValueError("PNG uses an unsupported compression/filter method")
            interlace = body[16]
            if interlace not in (0, 1):
                raise ValueError("PNG interlace method is invalid")
        elif kind == b"IDAT":
            if width is None:
                raise ValueError("PNG IDAT appears before IHDR")
            if idat_closed:
                raise ValueError("PNG IDAT chunks are not consecutive")
            if length == 0:
                raise ValueError("PNG IDAT chunk is empty")
            idat_seen = True
            idat_parts.append(body[4:])
        elif kind == b"IEND":
            iend_seen = True
            if end != len(data):
                raise ValueError("PNG has trailing bytes after IEND")
            break
        else:
            if idat_seen:
                idat_closed = True
        first_chunk = False
        offset = end
    if width is None or height is None:
        raise ValueError("PNG has no IHDR chunk")
    if not idat_seen:
        raise ValueError("PNG has no IDAT chunk (no image data)")
    if not iend_seen:
        raise ValueError("PNG is missing its IEND chunk")
    if width > DIM_CAP or height > DIM_CAP or width == 0 or height == 0:
        raise ValueError(
            f"PNG claims {width}x{height}, outside the "
            f"1..{DIM_CAP} gate")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    valid_depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8),
                    4: (8, 16), 6: (8, 16)}
    if channels is None or bit_depth not in valid_depths.get(color_type, ()):
        raise ValueError("PNG IHDR has an invalid colour type/bit depth")
    row_bits = width * channels * bit_depth
    row_bytes = (row_bits + 7) // 8
    plain_size = height * (1 + row_bytes)
    cap = plain_size * 7 if interlace else plain_size
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(b"".join(idat_parts), cap + 1)
    except zlib.error as exc:
        raise ValueError(f"PNG IDAT payload is not valid zlib data: {exc}")
    # No flush(): it would inflate the rest of the stream without a cap.
    # eof is only true once the whole stream fit inside the cap.
    if len(raw) > cap:
        raise ValueError("PNG IDAT payload expands past the size its IHDR implies")
    if not decoder.eof:
        raise ValueError("PNG IDAT payload is not a complete zlib stream")
    if decoder.unused_data:
        raise ValueError("PNG IDAT payload has trailing data after the zlib stream")
    if interlace == 0 and len(raw) != plain_size:
        raise ValueError("PNG IDAT payload does not match its IHDR dimensions")
    return width, height


def check_jpeg(data: bytes) -> tuple[int, int]:
    """Return (width, height) of a JPEG byte string, or raise ValueError.

    Walks the marker sequence, records dimensions at the first SOF
    frame marker, requires an SOS scan segment with at least one byte
    of scan data, and requires the EOI marker at the very end. Fill
    bytes (0xFF) between markers are skipped.
    """
    if len(data) < 4 or data[:2] != JPEG_MAGIC:
        raise ValueError("not a JPEG (bad SOI marker)")
    if not data.endswith(JPEG_END):
        raise ValueError("JPEG is missing its EOI marker")
    sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
           0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    pos = 2
    width = height = None
    sos_seen = False
    scan_at = None
    while pos + 1 < len(data):
        if data[pos] != 0xFF:
            raise ValueError(f"JPEG marker expected at offset {pos}")
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker == 0xD8:
            pos += 2
            continue
        if marker == 0xD9:
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if pos + 4 > len(data):
            raise ValueError("JPEG segment header runs past the end")
        (seg_len,) = struct.unpack(">H", data[pos + 2:pos + 4])
        if seg_len < 2 or pos + 2 + seg_len > len(data):
            raise ValueError("JPEG segment runs past the end")
        if marker in sof:
            if seg_len < 7:
                raise ValueError("JPEG SOF segment too short")
            height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
        if marker == 0xDA:
            sos_seen = True
            scan_at = pos + 2 + seg_len
            break
        pos += 2 + seg_len
    if width is None or height is None:
        raise ValueError("JPEG has no SOF frame marker")
    if not sos_seen:
        raise ValueError("JPEG has no SOS scan segment")
    if scan_at is None or len(data) - 2 <= scan_at:
        raise ValueError("JPEG has no scan data between SOS and EOI")
    return width, height


def check_image(data: bytes) -> tuple[str, int, int]:
    """Return (kind, width, height) for a gate-legal image, or raise."""
    if len(data) > BYTE_CAP:
        raise ValueError(
            f"image is {len(data)} bytes, over the {BYTE_CAP} byte gate")
    if data[:8] == PNG_MAGIC:
        width, height = check_png(data)
        return "PNG", width, height
    if data[:2] == JPEG_MAGIC:
        width, height = check_jpeg(data)
        return "JPEG", width, height
    raise ValueError("image is neither PNG nor JPEG (unknown magic bytes)")


def run(argv: list[str]) -> int:
    """Copy the bundled entry.png to the output directory (exit code)."""
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.join(here, "entry.png")
    try:
        with open(source, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        print(f"error: cannot read bundled entry.png: {exc}", file=sys.stderr)
        return 1
    try:
        kind, width, height = check_image(data)
    except ValueError as exc:
        print(f"error: bundled entry.png fails the gate: {exc}",
              file=sys.stderr)
        return 1
    if width > DIM_CAP or height > DIM_CAP:
        print(f"error: image is {width}x{height}, over the "
              f"{DIM_CAP}x{DIM_CAP} gate", file=sys.stderr)
        return 1
    if (width, height) != (WANT_WIDTH, WANT_HEIGHT):
        print(f"error: image is {width}x{height}, expected "
              f"{WANT_WIDTH}x{WANT_HEIGHT}", file=sys.stderr)
        return 1
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        os.makedirs(out_dir, exist_ok=True)
        dest = os.path.join(out_dir, "entry.png")
        with open(dest, "wb") as handle:
            handle.write(data)
    except OSError as exc:
        print(f"error: cannot write {dest}: {exc}", file=sys.stderr)
        return 1
    if "--report" in argv:
        print(f"{kind} {width}x{height} {len(data)} bytes "
              f"sha256={digest_hex(data)} -> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1:]))
