# Contributing to ChessAIPro

Thanks for helping. Bug reports with a FEN and the exact command are the most
useful contribution; pull requests are welcome too.

## Set up

```sh
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e . pytest ruff mypy
```

## Before you open a pull request

```sh
ruff check . && ruff format --check . && mypy
pytest -m "not slow"
pytest -m slow                  # required when board.py changes
chessaipro bench --depth 4      # paste before/after node counts for search changes
```

- **Move generation (`board.py`)**: every perft count must still match. Use
  `chessaipro perft <depth> --fen "<FEN>" --divide` to locate a discrepancy.
- **Search and evaluation**: report `bench` node counts before and after the
  change. Claims about playing strength need a match result (games, time
  control, opponent and score), not a single game.
- **UCI**: keep stdout reserved for protocol lines; diagnostics go to
  `info string`.
- Add a test for every bug fix. Keep the engine dependency-free at runtime.

## Commits and pull requests

Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`,
`fix:`, `perf:`, `docs:`, `test:`, `ci:`, `chore:`). Describe what changed and
how you verified it; the pull request template lists the checks.

## Reporting bugs

Open an issue with the **Bug report** form. Include the FEN (or the UCI
`position` command), the command or GUI you used, the output and what you
expected. Security problems go through the private process in
[SECURITY.md](SECURITY.md).

By participating you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
