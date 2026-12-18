# ChessAIPro

[![CI](https://github.com/Abolfazlrwm/ChessAIPro/actions/workflows/ci.yml/badge.svg)](https://github.com/Abolfazlrwm/ChessAIPro/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Abolfazlrwm/ChessAIPro)](https://github.com/Abolfazlrwm/ChessAIPro/releases/latest)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A chess engine written in pure Python, with no dependencies. It speaks the
**Universal Chess Interface (UCI)**, so it plays inside Cute Chess, Arena,
En Croissant or any other UCI GUI, and it has a terminal mode for quick games,
analysis and move-generator tests.

```text
$ chessaipro analyse --fen "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4" --depth 3
depth  1      mate 1  nodes       57  4.Qxf7#
bestmove Qxf7#
```

## What is verified

| Area | Evidence |
| --- | --- |
| Legal move generation | Perft counts match the [Chessprogramming Wiki reference](https://www.chessprogramming.org/Perft_Results) on all six standard positions, up to depth 5 from the start position: **16.9 million leaf nodes, zero mismatches**. The deep runs are a separate CI job. |
| Rules | Castling through or out of check, en passant (including the capture that would expose the king), all four promotions, threefold repetition, fifty-move rule, insufficient material, checkmate and stalemate. |
| Notation | FEN read/write round trip; SAN output and input with file/rank disambiguation, `+`/`#`, castling and promotions; UCI move strings. |
| Search | Finds mate in 1 and mate in 2, wins a hanging queen, scores checkmate and stalemate correctly, respects time and node limits, is deterministic for a fixed depth. |
| UCI | Handshake, `position startpos/fen … moves …`, `go depth/nodes/movetime/wtime/btime/winc/binc/movestogo/infinite`, `stop`, `setoption name Hash`. |
| Evaluation | Colour-symmetric: every test position scores the same as its mirror image with colours swapped. |

88 unit tests run on Linux (Python 3.11 to 3.14), Windows and macOS; `ruff` and
`mypy --strict` gate every change.

## Quick start

Requires Python 3.11 or newer.

```sh
# Latest release from GitHub
pipx install "git+https://github.com/Abolfazlrwm/ChessAIPro@v0.1.0"
# or the wheel attached to the release
pip install chessaipro-0.1.0-py3-none-any.whl
```

```sh
chessaipro play --color white --movetime 2000   # play in the terminal (SAN or UCI moves)
chessaipro analyse --fen "<FEN>" --depth 6      # best line with scores
chessaipro perft 5 --divide                     # move-generator test
chessaipro bench --depth 4                      # fixed-depth search over six positions
chessaipro                                      # no command: speak UCI on stdin/stdout
```

### Use it in a chess GUI

- **Cute Chess:** *Tools → Settings → Engines → +*, command `chessaipro`
  (on Windows the full path to `chessaipro.exe` in your Python `Scripts`
  folder), protocol **UCI**.
- **Arena:** *Engines → Install New Engine*, select `chessaipro.exe`.
- **En Croissant:** *Engines → Add new → Local*, select the same executable.

## Measured performance

Measured on an Intel Core i5-1235U laptop, Windows 11, CPython 3.13.5.

| Measurement | Result |
| --- | --- |
| `perft 5` from the start position | 4,865,609 nodes in 45 s (about 107 k nodes/s) |
| Deep perft suite (11 cases) | 16.9 M nodes in about 2.6 minutes |
| `bench --depth 4` (six positions) | 40,956 nodes in 1.1 s (about 37 k nodes/s) |
| `go movetime 1500` after 1.e4 e5 | completes depth 6 |
| Against a uniformly random mover, 100 ms per move | 20 wins in 20 games |

The last row is a smoke test for search and game rules, not a rating.
**No Elo is claimed yet**: pure Python searches roughly two orders of
magnitude fewer nodes per second than engines written in C/C++, and a
measured gauntlet is on the roadmap.

## How it works

| Module | Responsibility |
| --- | --- |
| [`board.py`](src/chessaipro/board.py) | 0x88 mailbox board, integer-encoded moves, make/unmake with an undo stack, incremental Zobrist hashing (en passant hashed only when a capture is possible), legality by king-safety test, FEN, SAN, draw rules, perft. |
| [`search.py`](src/chessaipro/search.py) | Iterative deepening; principal variation search; transposition table with mate scores stored relative to the node; null-move pruning; late move reductions; check extension; mate-distance pruning; quiescence search with delta pruning; move ordering by TT move, MVV-LVA, killers and history. |
| [`evaluate.py`](src/chessaipro/evaluate.py) | Material and piece-square tables from Tomasz Michniewski's [Simplified Evaluation Function](https://www.chessprogramming.org/Simplified_Evaluation_Function), king table tapered by game phase, bishop pair, rooks on open and half-open files, doubled, isolated and passed pawns, tempo. |
| [`uci.py`](src/chessaipro/uci.py) | Protocol loop with the search on a worker thread (so `stop` works while thinking) and clock management with soft and hard limits. |
| [`cli.py`](src/chessaipro/cli.py) | `play`, `analyse`, `perft`, `bench` and the default UCI mode. |

## Development

```sh
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e . pytest ruff mypy
pytest -m "not slow"            # 88 tests, about 2 s
pytest -m slow                  # deep perft, a few minutes
ruff check . && ruff format --check . && mypy
python scripts/random_gauntlet.py --games 20 --movetime 100
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Any change to `board.py` must keep every
perft count; any search change should report `bench` node counts before and
after.

## Roadmap

- Measured strength: SPRT-tested changes with `fastchess`/`cutechess-cli` and a
  gauntlet against engines with published ratings
- Learned evaluation (a small NNUE-style network trained on self-play
  positions), kept optional so the engine stays dependency-free
- Polyglot opening book, pondering and MultiPV in UCI
- Syzygy endgame tablebase probing

## فارسی

**ChessAIPro** یک موتور شطرنج به زبان پایتون خالص و بدون هیچ وابستگی است که
پروتکل UCI را پشتیبانی می‌کند؛ بنابراین در برنامه‌هایی مثل Cute Chess و Arena
قابل استفاده است و حالت بازی و تحلیل در ترمینال هم دارد. درستی تولید حرکت‌ها با
آزمون perft روی شش موقعیت استاندارد (۱۶٫۹ میلیون گره، بدون هیچ اختلاف) سنجیده
شده و جست‌وجو از آلفا-بتا با تعمیق تدریجی، جدول جابه‌جایی، هرس حرکت تهی و
جست‌وجوی سکون استفاده می‌کند. هنوز ادعای ریتینگ (Elo) نمی‌شود؛ اندازه‌گیری
قدرت بازی در برنامهٔ کار است.

## License

[MIT](LICENSE) © 2026 Abolfazl Ranjbaran
