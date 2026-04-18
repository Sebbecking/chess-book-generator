#!/usr/bin/env python3
"""
Typeset a beautiful LaTeX chess puzzle book from the Lichess puzzle dump.

Download the dump from
    https://database.lichess.org/lichess_db_puzzle.csv.zst  (~280 MB)

Columns in the CSV are PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,
NbPlays,Themes,GameUrl,OpeningTags.

Usage examples:
    # Default: mating puzzles around 1500, solutions in a back-of-book chapter,
    # and game metadata (players, Elo, time control) shown under every board.
    python3 -m venv .venv
    .venv/bin/pip install python-chess zstandard
    .venv/bin/python generate_book.py --csv lichess_db_puzzle.csv.zst
    latexmk -xelatex book.tex

    # Forcing mates only with a specific Elo band, rotated-solution layout:
    .venv/bin/python generate_book.py --csv ... \\
        --rating-min 1800 --rating-max 1900 \\
        --solutions samepage --hint mate-count
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import chess


# ---------------------------------------------------------------------------
# Themes
# ---------------------------------------------------------------------------


THEME_DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "backRankMate": (
        "Back-Rank Mate",
        "A rook or queen crashes through on the opponent’s home rank while "
        "the king’s own pawns form the roof. A single luft can save it — or "
        "be missed.",
    ),
    "smotheredMate": (
        "Smothered Mate",
        "A knight delivers the final blow to a king suffocated by its own "
        "pieces. The pattern is older than the printing press.",
    ),
    "arabianMate": (
        "The Arabian Mate",
        "Knight and rook corner the king on the edge of the board — an "
        "ancient pattern still alive in modern play.",
    ),
    "anastasiaMate": (
        "Anastasia’s Mate",
        "A knight and rook cooperate to mate a king pressed against the side "
        "of the board, named after a novel of 1803.",
    ),
    "hookMate": (
        "The Hook Mate",
        "Knight, rook, and pawn hook the king into a net from which it "
        "cannot escape.",
    ),
    "dovetailMate": (
        "The Dovetail Mate",
        "Two of the king’s own pieces seal its fate; a queen delivers the "
        "geometric blow.",
    ),
    "bodenMate": (
        "Boden’s Mate",
        "Two bishops on criss-crossing diagonals — a geometric signature "
        "once used to finish a famous game in 1853.",
    ),
    "doubleBishopMate": (
        "Double Bishop Mate",
        "Two bishops on neighbouring diagonals deliver the final blow, often "
        "after a queen sacrifice cracks the king’s cover.",
    ),
    "mateIn1": ("Mate in One", "A single stroke ends the game. Look for checks first."),
    "mateIn2": ("Mate in Two", "Two-move forced mates. Consider every enemy reply before committing."),
    "mateIn3": ("Mate in Three", "Three-move combinations, often built around sacrifice and interference."),
    "mateIn4": ("Mate in Four", "Four-move mating nets demand patience and precision."),
    "mateIn5": ("Mate in Five", "Deep forced mates. Many look impossible until the key move reveals the geometry."),
    # Tactical motifs (used if the reader passes them as --themes)
    "fork":           ("The Fork",           "One piece attacking two targets at once."),
    "pin":            ("The Pin",            "A piece shackled to what sits behind it."),
    "skewer":         ("The Skewer",         "Like a pin, but with the higher-value piece in front."),
    "discoveredAttack": ("Discovered Attack","Move one piece, unleash another."),
    "deflection":     ("Deflection",         "Force a defender to abandon its post."),
    "sacrifice":      ("Sacrifice",          "A trade of material for something bigger — tempo, mate, or truth."),
    "attraction":     ("Attraction",         "Lure an enemy piece to a square where it is vulnerable."),
    "clearance":      ("Clearance",          "Vacate a key square or line for another piece."),
    "interference":   ("Interference",       "Block a defender’s line of influence."),
    "zugzwang":       ("Zugzwang",           "The compulsion to move, and every move a wound."),
    # Additional motifs
    "doubleCheck":    ("Double Check",       "Two attackers at once; the king must run, no parry will do."),
    "xRayAttack":     ("The X-Ray Attack",   "Strike through an enemy piece to the target behind it."),
    "hangingPiece":   ("Hanging Pieces",     "An undefended piece invites collection — find the claim."),
    "trappedPiece":   ("Trapping a Piece",   "A piece with nowhere to go; cut off its last retreat."),
    "exposedKing":    ("The Exposed King",   "With the king stripped of cover, small threats become decisive."),
    "advancedPawn":   ("Advanced Pawns",     "A pawn deep in enemy territory changes the calculus of every line."),
    "promotion":      ("Promotion",          "The final rank turns a pawn into something else entirely."),
    "underPromotion": ("Underpromotion",     "The quiet heroism of choosing a knight, rook, or bishop instead."),
    "enPassant":      ("En Passant",         "The rarest capture, and sometimes the only one that works."),
    "capturingDefender": (
        "Capturing the Defender",
        "Remove the piece that holds the target, and the target falls.",
    ),
    "defensiveMove":  ("Defensive Moves",    "Not every puzzle calls for attack — find the resource that holds."),
    "quietMove":      ("The Quiet Move",     "Neither check nor capture, but the move that wins all the same."),
    "intermezzo":     ("Zwischenzug",        "An in-between move that changes the sequence before the obvious reply."),
    "kingsideAttack": ("Kingside Attack",    "Pressure builds on the king’s wing; every piece joins the march."),
    "queensideAttack": ("Queenside Attack",  "The assault comes from the other flank, usually slower but just as final."),
    "castling":       ("Castling",           "Two moves at once — and sometimes the move that wins the game."),
    # Phases
    "opening":        ("The Opening",        "Early-game tactics: punishing inaccuracies in the first dozen moves."),
    "middlegame":     ("The Middlegame",     "The thick of the fight, where plans collide with calculation."),
    "endgame":        ("The Endgame",        "Fewer pieces, sharper edges; every tempo counts."),
    # Endgame types
    "pawnEndgame":    ("Pawn Endgames",      "Only pawns and kings remain — opposition and tempo decide everything."),
    "rookEndgame":    ("Rook Endgames",      "The most common endgame on the board, and the most studied."),
    "queenEndgame":   ("Queen Endgames",     "Long diagonals, perpetual threats, and the art of the check."),
    "bishopEndgame":  ("Bishop Endgames",    "Coloured squares and distant diagonals; the bishop’s reach decides."),
    "knightEndgame":  ("Knight Endgames",    "Short-ranged and stubborn — every tempo asks a different question."),
    "queenRookEndgame": (
        "Queen and Rook Endgames",
        "Heavy pieces in the final phase; coordination turns into mating nets fast.",
    ),
}


DEFAULT_THEMES = [
    "backRankMate",
    "smotheredMate",
    "arabianMate",
    "anastasiaMate",
    "hookMate",
    "dovetailMate",
    "bodenMate",
    "doubleBishopMate",
]


def humanise(theme: str) -> str:
    out = []
    for i, ch in enumerate(theme):
        if ch.isupper() and i > 0 and not theme[i - 1].isupper():
            out.append(" ")
        out.append(ch)
    return "".join(out).title() if out else theme


def theme_display(theme: str) -> tuple[str, str]:
    if theme in THEME_DESCRIPTIONS:
        return THEME_DESCRIPTIONS[theme]
    return humanise(theme), ""


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------


@dataclass
class Puzzle:
    id: str
    fen_after_setup: str
    side_to_move: str
    solution_san: list[str]
    rating: int
    themes: list[str]
    game_url: str
    ends_in_mate: bool
    mate_in: int = 0         # solver moves to mate; 0 if not a forced mate
    white_name: str = ""
    white_elo: str = ""
    black_name: str = ""
    black_elo: str = ""
    speed: str = ""
    time_control: str = ""


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------


def open_csv(path: Path) -> io.TextIOBase:
    if path.suffix == ".zst":
        try:
            import zstandard  # type: ignore
        except ImportError:
            sys.exit("Install `zstandard` (pip install zstandard) to read .zst files.")
        raw = path.open("rb")
        dctx = zstandard.ZstdDecompressor()
        return io.TextIOWrapper(dctx.stream_reader(raw), encoding="utf-8")
    return path.open("r", encoding="utf-8", newline="")


def collect_by_theme(
    path: Path,
    themes: list[str],
    rating_min: int,
    rating_max: int,
    per_theme: int,
    rng: random.Random,
    require_mate: bool,
) -> dict[str, list[dict[str, str]]]:
    samples: list[list[dict]] = [[] for _ in themes]
    seen_counts: list[int] = [0] * len(themes)

    scanned = 0
    with open_csv(path) as f:
        reader = csv.DictReader(f)
        for row in reader:
            scanned += 1
            if scanned % 500_000 == 0:
                print(f"  scanned {scanned:,} rows…", file=sys.stderr)
            try:
                rating = int(row["Rating"])
            except (KeyError, ValueError):
                continue
            if not (rating_min <= rating <= rating_max):
                continue
            row_themes = set(row.get("Themes", "").split())
            if require_mate and "mate" not in row_themes:
                continue
            for idx, t in enumerate(themes):
                if t in row_themes:
                    seen_counts[idx] += 1
                    bucket = samples[idx]
                    if len(bucket) < per_theme:
                        bucket.append(row)
                    else:
                        j = rng.randint(0, seen_counts[idx] - 1)
                        if j < per_theme:
                            bucket[j] = row
                    break

    return {t: s for t, s in zip(themes, samples)}


def puzzle_from_csv(row: dict[str, str], require_mate: bool) -> Puzzle | None:
    board = chess.Board(row["FEN"])
    uci_moves = row["Moves"].split()
    if len(uci_moves) < 2:
        return None
    setup_uci, *solution_uci = uci_moves
    setup_move = chess.Move.from_uci(setup_uci)
    board.push(setup_move)
    solution_san: list[str] = []
    for uci in solution_uci:
        mv = chess.Move.from_uci(uci)
        solution_san.append(board.san(mv))
        board.push(mv)

    if not solution_san:
        return None
    ends_in_mate = solution_san[-1].endswith("#")
    if require_mate and not ends_in_mate:
        return None
    if require_mate and len(solution_san) % 2 == 0:
        return None  # solver must deliver mate themselves
    mate_in = (len(solution_san) + 1) // 2 if ends_in_mate else 0

    post = chess.Board(row["FEN"])
    post.push(setup_move)
    solver_side = "White" if post.turn == chess.WHITE else "Black"
    return Puzzle(
        id=row["PuzzleId"],
        fen_after_setup=post.fen(),
        side_to_move=solver_side,
        solution_san=solution_san,
        rating=int(row["Rating"]),
        themes=row.get("Themes", "").split(),
        game_url=row.get("GameUrl", ""),
        ends_in_mate=ends_in_mate,
        mate_in=mate_in,
    )


# ---------------------------------------------------------------------------
# Game metadata
# ---------------------------------------------------------------------------


GAME_ID_RE = re.compile(r"lichess\.org/([A-Za-z0-9]{8})")


def extract_game_id(url: str) -> str:
    m = GAME_ID_RE.search(url or "")
    return m.group(1) if m else ""


def parse_pgn_tags(pgn: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    for line in pgn.splitlines():
        m = re.match(r'\[(\w+)\s+"(.*)"\]\s*$', line.strip())
        if m:
            tags[m.group(1)] = m.group(2)
    return tags


def format_time_control(tc: str) -> str:
    if not tc or "+" not in tc:
        return tc or ""
    secs_s, inc = tc.split("+", 1)
    try:
        secs = int(secs_s)
    except ValueError:
        return tc
    mins, rem = divmod(secs, 60)
    base = f"{mins}:{rem:02}" if rem else f"{mins}"
    return f"{base}+{inc}"


def classify_speed(event: str, tc: str) -> str:
    for s in ("UltraBullet", "Bullet", "Blitz", "Rapid", "Classical", "Correspondence"):
        if s.lower() in (event or "").lower():
            return s
    if tc and "+" in tc:
        try:
            secs = int(tc.split("+", 1)[0])
        except ValueError:
            return ""
        if secs < 30:    return "UltraBullet"
        if secs < 180:   return "Bullet"
        if secs < 480:   return "Blitz"
        if secs < 1500:  return "Rapid"
        return "Classical"
    return ""


def fetch_game_meta(game_id: str, timeout: float = 15.0) -> dict[str, str]:
    url = (
        f"https://lichess.org/game/export/{game_id}"
        f"?pgnInJson=false&clocks=false&evals=false"
    )
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/x-chess-pgn",
            "User-Agent": "lichess-book/0.3",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return parse_pgn_tags(resp.read().decode("utf-8", errors="replace"))


def enrich_with_meta(puzzles: list[Puzzle], pause: float = 0.3) -> None:
    for i, p in enumerate(puzzles, 1):
        gid = extract_game_id(p.game_url)
        if not gid:
            continue
        try:
            tags = fetch_game_meta(gid)
        except Exception as e:
            print(f"  [{i}/{len(puzzles)}] meta failed for {p.id}: {e}",
                  file=sys.stderr)
            time.sleep(pause)
            continue
        p.white_name = tags.get("White", "")
        p.white_elo = tags.get("WhiteElo", "")
        p.black_name = tags.get("Black", "")
        p.black_elo = tags.get("BlackElo", "")
        raw_tc = tags.get("TimeControl", "")
        p.time_control = format_time_control(raw_tc)
        p.speed = classify_speed(tags.get("Event", ""), raw_tc)
        print(f"  [{i}/{len(puzzles)}] {p.id}  {p.white_name} vs {p.black_name}  "
              f"{p.speed} {p.time_control}", file=sys.stderr)
        time.sleep(pause)


# ---------------------------------------------------------------------------
# LaTeX helpers
# ---------------------------------------------------------------------------


FIGURINE = {
    "K": r"\figK{}",
    "Q": r"\figQ{}",
    "R": r"\figR{}",
    "B": r"\figB{}",
    "N": r"\figN{}",
}


def latex_escape(s: str) -> str:
    return (
        s.replace("\\", r"\textbackslash{}")
        .replace("&", r"\&")
        .replace("%", r"\%")
        .replace("$", r"\$")
        .replace("#", r"\#")
        .replace("_", r"\_")
        .replace("{", r"\{")
        .replace("}", r"\}")
    )


def figurine_san(san: str) -> str:
    if not san:
        return san
    head = san[0]
    rest = san[1:]
    if head in FIGURINE:
        piece = FIGURINE[head]
    else:
        piece = head if head not in "&%$#_{}" else "\\" + head
    out: list[str] = []
    for ch in rest:
        if ch in "&%$#_{}":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return piece + "".join(out)


def fmt_solution(p: Puzzle) -> str:
    """Figurine moves joined with a thin space, no move numbers."""
    return r"\movesep{}".join(figurine_san(m) for m in p.solution_san)


def humanise_theme(theme: str) -> str:
    out = []
    for i, ch in enumerate(theme):
        if ch.isupper() and i > 0 and not theme[i - 1].isupper():
            out.append(" ")
        out.append(ch)
    return "".join(out)


NOISE_TAGS = {
    "mate", "long", "short", "veryLong", "oneMove",
    "middlegame", "endgame", "opening", "master", "masterVsMaster",
    "crushing", "advantage", "equality",
}


def fmt_tags(p: Puzzle) -> str:
    interesting = [humanise_theme(t) for t in p.themes if t not in NOISE_TAGS]
    if not interesting:
        return ""
    return ", ".join(latex_escape(t) for t in interesting)


NUMBER_WORDS = {
    1: "one", 2: "two", 3: "three", 4: "four",
    5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
}


def fmt_prompt(p: Puzzle, hint: str) -> str:
    side = p.side_to_move
    if hint == "none":
        return ""
    if hint == "side":
        return f"{side} to play"
    if hint == "win":
        # Single-move puzzles get the tighter phrasing.
        if len(p.solution_san) <= 1:
            return f"{side} to play — find the only winning move"
        return f"{side} to play — find the best move"
    if hint == "mate":
        return f"{side} to play and mate"
    if hint == "mate-count":
        if not p.ends_in_mate:
            if len(p.solution_san) <= 1:
                return f"{side} to play — find the only winning move"
            return f"{side} to play — find the best move"
        word = NUMBER_WORDS.get(p.mate_in, str(p.mate_in))
        return f"{side} to move, mate in {word}"
    return ""


def fmt_meta(p: Puzzle) -> str:
    if not (p.white_name or p.black_name):
        return ""

    def player(name: str, elo: str) -> str:
        pieces = [latex_escape(name)] if name else []
        if elo:
            pieces.append(f"({latex_escape(elo)})")
        return "~".join(pieces)

    w = player(p.white_name, p.white_elo)
    b = player(p.black_name, p.black_elo)
    vs = f"{w} \\metasep{{}} {b}" if w and b else (w or b)

    extras = []
    if p.speed:
        extras.append(latex_escape(p.speed))
    if p.time_control:
        extras.append(latex_escape(p.time_control))
    if extras:
        vs += r" \metadot{} " + " ".join(extras)
    return vs


# ---------------------------------------------------------------------------
# Template loading
# ---------------------------------------------------------------------------


def load_template(name: str, template_dir: Path) -> str:
    path = template_dir / f"{name}.tex"
    if not path.exists():
        sys.exit(f"Template not found: {path}")
    return path.read_text(encoding="utf-8")


def render(
    chapters: list[tuple[str, list[Puzzle]]],
    args: argparse.Namespace,
) -> str:
    total = sum(len(ps) for _, ps in chapters)
    n_chapters = sum(1 for _, ps in chapters if ps)

    preamble = (
        load_template("preamble", args.template_dir)
        .replace("%BOOKTITLE%", latex_escape(args.title))
    )

    front = (
        load_template("front_matter", args.template_dir)
        .replace("%SUBTITLE%", latex_escape(args.subtitle))
        .replace("%TARGET%", str((args.rating_min + args.rating_max) // 2))
        .replace("%TOL%", str((args.rating_max - args.rating_min) // 2))
        .replace("%COUNT%", str(total))
        .replace("%CHAPTERS%", str(n_chapters))
    )

    # Boolean toggles, emitted after \begin{document}.
    toggles: list[str] = []
    if args.solutions == "samepage":
        toggles.append(r"\puzzlesamepagetrue")
    if args.hide_metadata or args.no_meta:
        toggles.append(r"\showmetafalse")
    if not args.tags:
        toggles.append(r"\showtagsfalse")

    body: list[str] = [preamble, r"\begin{document}"]
    body.extend(toggles)
    body.append(front)

    # ---- Main body: chapters + puzzle pages -------------------------------
    for theme, puzzles in chapters:
        if not puzzles:
            continue
        title, desc = theme_display(theme)
        body.append(
            r"\themechapter{%s}{%s}" % (latex_escape(title), latex_escape(desc))
        )
        for p in puzzles:
            # In "chapter" mode, no solution is rendered on the puzzle page.
            # In "samepage" and (solutions-present) modes, pass the solution so
            # the macro's \ifpuzzlesamepage branch uses it.
            solution = fmt_solution(p) if args.solutions == "samepage" else ""
            body.append(
                r"\puzzlepage{%s}{%s}{%s}{%s}{%s}"
                % (
                    p.fen_after_setup,
                    fmt_prompt(p, args.hint),
                    fmt_meta(p),
                    solution,
                    fmt_tags(p),
                )
            )

    # ---- Back matter: separate Solutions chapter ------------------------
    if args.solutions == "chapter":
        body.append(r"\solutionsheading")
        n = 0
        for theme, puzzles in chapters:
            if not puzzles:
                continue
            section_title, _ = theme_display(theme)
            body.append(r"\solutionsection{%s}" % latex_escape(section_title))
            for p in puzzles:
                n += 1
                prompt = fmt_prompt(p, args.hint)
                body.append(
                    r"\solutionentry{%d}{%s}{%s}"
                    % (n, prompt, fmt_solution(p))
                )

    body.append(load_template("back_matter", args.template_dir))
    body.append(r"\end{document}")
    return "\n".join(body)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


HINT_CHOICES = ["mate-count", "mate", "win", "side", "none"]
SOLUTION_CHOICES = ["chapter", "samepage", "hidden"]


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Build a LaTeX chess puzzle book from the Lichess puzzle dump.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    # --- Input ---
    ap.add_argument("--csv", type=Path, required=True,
                    help="Lichess puzzle CSV or .csv.zst")

    # --- Rating range ---
    ap.add_argument("--rating", type=int, default=1500,
                    help="target puzzle rating (centre of window)")
    ap.add_argument("--tolerance", type=int, default=40,
                    help="rating window +/- around --rating")
    ap.add_argument("--rating-min", type=int, default=None,
                    help="override: minimum rating (takes precedence over --rating)")
    ap.add_argument("--rating-max", type=int, default=None,
                    help="override: maximum rating")

    # --- Selection ---
    ap.add_argument("--themes", nargs="+", default=DEFAULT_THEMES,
                    help="Lichess theme names, one chapter per theme")
    ap.add_argument("--per-theme", type=int, default=8,
                    help="max puzzles per chapter")
    ap.add_argument("--seed", type=int, default=None,
                    help="RNG seed for reproducibility")
    ap.add_argument("--include-non-mate", action="store_true",
                    help="don't restrict to puzzles that end in checkmate")

    # --- Presentation ---
    ap.add_argument("--hint", choices=HINT_CHOICES, default="mate-count",
                    help="prompt shown under each puzzle")
    ap.add_argument("--solutions", choices=SOLUTION_CHOICES, default="chapter",
                    help="where solutions appear: a separate back-of-book chapter, "
                         "upside-down on the same page, or not at all")
    ap.add_argument("--hide-metadata", action="store_true",
                    help="don't SHOW the game metadata line (fetching is still on "
                         "unless --no-meta is also given)")
    ap.add_argument("--no-meta", action="store_true",
                    help="skip fetching player/time-control metadata over the network")
    ap.add_argument("--tags", action=argparse.BooleanOptionalAction, default=False,
                    help="show the theme-tag line under each puzzle "
                         "(default off: tags can spoil the solution)")
    ap.add_argument("--title", default="A Book of Chess Puzzles",
                    help="book title (title page + running head)")
    ap.add_argument("--subtitle", default="selected from the Lichess puzzle database",
                    help="single line shown under the title on the title page")

    # --- Output ---
    ap.add_argument("--out", type=Path, default=Path("book.tex"),
                    help="output .tex file")
    ap.add_argument("--template-dir", type=Path,
                    default=Path(__file__).resolve().parent / "templates",
                    help="directory containing preamble.tex and front_matter.tex")

    args = ap.parse_args()

    # Resolve rating range.
    if args.rating_min is None:
        args.rating_min = args.rating - args.tolerance
    if args.rating_max is None:
        args.rating_max = args.rating + args.tolerance
    if args.rating_min > args.rating_max:
        sys.exit("--rating-min must be <= --rating-max")

    # Adjust default hint if mate puzzles aren't guaranteed.
    if args.include_non_mate and args.hint in ("mate-count", "mate"):
        print(f"Note: --include-non-mate with --hint={args.hint} can produce "
              "nonsense prompts (a puzzle may not end in mate). Consider --hint=win.",
              file=sys.stderr)

    rng = random.Random(args.seed)

    print(
        f"Scanning {args.csv} for rating {args.rating_min}–{args.rating_max}, "
        f"{len(args.themes)} chapter(s), up to {args.per_theme} per chapter…",
        file=sys.stderr,
    )
    buckets = collect_by_theme(
        args.csv,
        args.themes,
        args.rating_min,
        args.rating_max,
        args.per_theme,
        rng,
        require_mate=not args.include_non_mate,
    )

    chapters: list[tuple[str, list[Puzzle]]] = []
    all_puzzles: list[Puzzle] = []
    for theme in args.themes:
        rows = buckets.get(theme, [])
        built: list[Puzzle] = []
        for r in rows:
            p = puzzle_from_csv(r, require_mate=not args.include_non_mate)
            if p is not None:
                built.append(p)
        rng.shuffle(built)
        chapters.append((theme, built))
        all_puzzles.extend(built)
        print(f"  {theme:<22} {len(built):>3} puzzles", file=sys.stderr)

    if not all_puzzles:
        sys.exit("No puzzles matched. Widen --tolerance or check --themes.")

    if not (args.no_meta or args.hide_metadata):
        print(f"Fetching game metadata for {len(all_puzzles)} puzzles…",
              file=sys.stderr)
        enrich_with_meta(all_puzzles)

    tex = render(chapters, args)
    args.out.write_text(tex, encoding="utf-8")
    print(
        f"Wrote {args.out} "
        f"({len(all_puzzles)} puzzles across "
        f"{sum(1 for _, ps in chapters if ps)} chapters).",
        file=sys.stderr,
    )
    print(f"Compile with:  latexmk -xelatex {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
