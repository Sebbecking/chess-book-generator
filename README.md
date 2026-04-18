# lichess-book

A small pipeline that turns the public [Lichess puzzle
database](https://database.lichess.org/#puzzles) into a printable LaTeX book:
one puzzle per page with a figurine-notation diagram, plus a *Solutions*
chapter in the back. Roughly like a practice book you'd find in a chess
shop, but built from whatever slice of the Lichess corpus you care to
filter for.

![sample](example.pdf)

## What you get

- One chapter per Lichess theme (default: eight classic mating patterns)
- A5 page layout with hatched dark squares, figurine pieces, fancy headers
- Optional per-puzzle metadata line (players, Elos, time control) fetched
  from the Lichess game export API
- Configurable prompt style (mate-in-N, "find the mate", "find the winning
  move", or no hint at all)
- Solutions either in a back-of-book chapter (default), upside-down on the
  puzzle page, or hidden entirely
- Deterministic output via `--seed`

## Quick start

1. Grab the puzzle dump (≈800 MB compressed):
   ```
   curl -O https://database.lichess.org/lichess_db_puzzle.csv.zst
   ```
2. Install the Python deps and a TeX engine with `xelatex` (MacTeX on
   macOS, TeX Live on Linux, MiKTeX on Windows):
   ```
   python3 -m venv .venv
   .venv/bin/pip install python-chess zstandard pypdfium2
   ```
3. Build:
   ```
   ./render.sh                 # macOS / Linux
   .\render.ps1                # Windows PowerShell
   ```
   The script calls `generate_book.py` and then runs `xelatex` (or
   `latexmk`) to produce `book.pdf`.

## Common tweaks

All extra args pass straight through to `generate_book.py`:

```
./render.sh --rating 1800 --tolerance 60 --per-theme 12
./render.sh --hint find-mate --solutions samepage --tags
./render.sh --no-meta           # skip the network fetch entirely
./render.sh --themes fork pin skewer --per-theme 10
./render.sh --include-non-mate --hint win
```

Useful flags:

| flag                      | default    | effect                               |
|---------------------------|------------|--------------------------------------|
| `--rating N --tolerance T`| 1500 / 40  | puzzle rating window                 |
| `--rating-min / --rating-max` | —      | override the window explicitly       |
| `--themes ...`            | 8 mates    | one chapter per named theme          |
| `--per-theme N`           | 8          | puzzles per chapter                  |
| `--hint`                  | mate-count | `mate-count`, `mate`, `win`, `side`, `none` |
| `--solutions`             | chapter    | `chapter`, `samepage`, `hidden`      |
| `--tags`                  | off        | show theme-tag line (spoilery)       |
| `--hide-metadata`         | off        | fetched but not printed              |
| `--no-meta`               | off        | skip the network fetch               |
| `--include-non-mate`      | off        | allow puzzles that don't end in mate |
| `--seed N`                | random     | reproducible selection               |
| `--title / --subtitle`    | —          | front matter text                    |

Run `python generate_book.py --help` for the full list.

## Layout

```
generate_book.py          # CSV → book.tex renderer
templates/preamble.tex    # document class, fonts, chess macros
templates/front_matter.tex# title page + TOC
templates/back_matter.tex # colophon / CC0 notice
assets/cc-zero-badge.png  # CC0 badge shown on the colophon page
render.sh / render.ps1    # one-shot build wrapper
example.pdf               # committed sample build
LICENSE                   # CC0 1.0 Universal
```

The LaTeX is XeTeX-flavoured and relies on the `chessboard`, `xskak`,
`chessfss` (figurines), `fontspec` and `fancyhdr` packages. The default
font chain is Iowan Old Style → Baskerville → Charter for the body, and
Avenir Next → Helvetica Neue for chess notation; override by editing
`templates/preamble.tex` if none of those are installed.

## License

Released under [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/)
— public domain, no rights reserved. The upstream Lichess puzzle and game
databases are also CC0, so generated books inherit the same status.

## Notes

- The puzzle IDs in the Lichess CSV map to real games; with metadata on,
  the script issues one `lichess.org/game/export/{id}` request per
  puzzle. Pass `--no-meta` if you want a purely offline build or just
  don't care about the player line.
- The `.zst` dump is big and rotates monthly; it is intentionally kept
  out of version control.
- Building `example.pdf` at the committed settings (20 puzzles per theme
  over 18 themes — eight mating patterns plus ten tactical motifs) takes
  a few minutes. The bulk of that time is scanning the CSV and fetching
  game metadata.
