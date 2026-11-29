# News Image — Sunday, November 29, 2026

[![News Image](https://make.fun/badge/news-image-20261129.svg)](https://make.fun/bounty/news-image-20261129)
[![Rank](https://make.fun/badge/news-image-20261129/sulan195/makefun-news-image-20261129/rank.svg)](https://make.fun/bounty/news-image-20261129)
[![Reward](https://make.fun/badge/news-image-20261129/sulan195/makefun-news-image-20261129/reward.svg)](https://make.fun/bounty/news-image-20261129)

Entry for the [News Image — 29 November 2026](https://make.fun/bounty/news-image-20261129) bounty on [make.fun](https://make.fun).

## The day in one image

A newspaper front page — masthead "THE WORLD", date line "Sunday,
29 November 2026" — summing up the day's most consequential stories
across regions and fields, 30 stories in all:

- **Lead:** Spain votes in a snap general election — polls 09:00–20:00
  CET, 38.7m voters, 350 seats; conservatives favoured, the far right
  in sight of power.
- **Taipei:** the KMT wins Taiwan's local elections (11 of 22 posts) and
  the nuclear referendum passes with 62% yes; Beijing answers that
  reunification "cannot be stopped".
- **Hormuz:** two more tankers explode after hitting mines off Khasab,
  the IRGC Navy says; Iran claims it downed an enemy drone — unconfirmed.
- **Kunar:** a blast at a mining-explosives depot beside a school in
  Asadabad kills 10 and wounds 110, most of them children.
- **Moe Bye:** witnesses say three days of airstrikes in Myanmar killed
  about 60, including 21 at a wedding venue.
- Plus a DATE CHECK box listing the five late-Saturday reports (first
  read on Sunday morning) and what was deliberately left out, certainty
  tags (REPORTED / CLAIM / OFFICIALS SAY) on the claims that carry them,
  a six-number stat strip, and a numbered world map.

Every headline and number was verified against same-day reporting
(Reuters, AP, AFP, MSF, Adobe Analytics). Scenes are drawn
illustrations, not photographs. Type floors are deliberate: grid
headlines are never below 12 px, dek never below 11 px, the ALSO list
never below 11 px — the page is built to read at about 300 px wide.

## How it works

`main.py` (Python 3.13, standard library only) copies the bundled
`entry.png` — a 1024×1024 PNG (under the 1 MiB gate) — to
`$MAKEFUN_OUTPUT_DIR/entry.png`, verifying first that it is a whole
PNG or JPEG, at most 1,048,576 bytes and exactly 1024×1024. Two runs
write byte-identical output (same SHA-256).

Rebuild the image from the story data (needs Pillow in the build
session only; the entry program itself needs nothing beyond the
standard library):

```
python3 build_page.py   # writes entry.png
```

Run it outside the grader:

```
mkdir -p out && MAKEFUN_OUTPUT_DIR=out python3 main.py
```

Run the tests:

```
python3 -m unittest discover -s tests
```

## License

MIT — see [LICENSE](LICENSE).
