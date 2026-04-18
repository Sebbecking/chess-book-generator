# Build book.pdf from lichess_db_puzzle.csv.zst.
# Usage:  .\render.ps1 [extra args passed through to generate_book.py]
# Example: .\render.ps1 --rating 1800 --per-theme 10
$ErrorActionPreference = "Stop"

Set-Location -LiteralPath $PSScriptRoot

# --- pick python ---------------------------------------------------------
if (Test-Path ".venv\Scripts\python.exe") {
  $py = ".venv\Scripts\python.exe"
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
  $py = "py"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
  $py = "python"
} else {
  throw "need .venv\Scripts\python.exe or python on PATH"
}

# --- pick TeX engine -----------------------------------------------------
$hasLatexmk = [bool](Get-Command latexmk -ErrorAction SilentlyContinue)
$hasXelatex = [bool](Get-Command xelatex -ErrorAction SilentlyContinue)
if (-not ($hasLatexmk -or $hasXelatex)) {
  throw "no xelatex/latexmk found (install MiKTeX or TeX Live)"
}

$csv = if ($env:CSV) { $env:CSV } else { "lichess_db_puzzle.csv.zst" }
if (-not (Test-Path $csv)) {
  throw "$csv not found. Download from https://database.lichess.org/#puzzles"
}

& $py generate_book.py --csv $csv @args
if ($LASTEXITCODE -ne 0) { throw "generate_book.py failed" }

if ($hasLatexmk) {
  & latexmk -xelatex -interaction=nonstopmode book.tex
} else {
  & xelatex -interaction=nonstopmode book.tex
  & xelatex -interaction=nonstopmode book.tex
}
if ($LASTEXITCODE -ne 0) { throw "xelatex failed" }

Write-Host "book.pdf built."
