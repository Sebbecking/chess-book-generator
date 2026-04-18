#!/usr/bin/env bash
# Build book.pdf from lichess_db_puzzle.csv.zst.
# Usage:  ./render.sh [extra args passed through to generate_book.py]
# Example: ./render.sh --rating 1800 --per-theme 10
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"

# --- pick python ---------------------------------------------------------
if [[ -x ".venv/bin/python" ]]; then
  PY=".venv/bin/python"
elif command -v python3 >/dev/null; then
  PY="python3"
else
  echo "error: need .venv/bin/python or python3 on PATH" >&2
  exit 1
fi

# --- pick TeX engine -----------------------------------------------------
if command -v latexmk >/dev/null; then
  TEX=(latexmk -xelatex -interaction=nonstopmode)
elif [[ -x "/Library/TeX/texbin/latexmk" ]]; then
  TEX=(/Library/TeX/texbin/latexmk -xelatex -interaction=nonstopmode)
elif command -v xelatex >/dev/null; then
  # No latexmk — run xelatex twice for TOC.
  TEX=(bash -c 'xelatex -interaction=nonstopmode "$1" && xelatex -interaction=nonstopmode "$1"' _)
elif [[ -x "/Library/TeX/texbin/xelatex" ]]; then
  TEX=(bash -c '/Library/TeX/texbin/xelatex -interaction=nonstopmode "$1" && /Library/TeX/texbin/xelatex -interaction=nonstopmode "$1"' _)
else
  echo "error: no xelatex/latexmk found (install MacTeX, TeX Live or MiKTeX)" >&2
  exit 1
fi

CSV="${CSV:-lichess_db_puzzle.csv.zst}"
if [[ ! -f "$CSV" ]]; then
  echo "error: $CSV not found. Download from https://database.lichess.org/#puzzles" >&2
  exit 1
fi

"$PY" generate_book.py --csv "$CSV" "$@"
"${TEX[@]}" book.tex
echo "book.pdf built."
