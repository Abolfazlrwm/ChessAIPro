# Changelog

All notable changes to this project are documented in this file. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-18

### Added

- Pure-Python chess engine with a 0x88 board, integer-encoded moves,
  make/unmake and incremental Zobrist hashing.
- Legal move generation verified by perft on the six standard positions up to
  depth 5 (16.9 million leaf nodes, all matching the reference counts).
- Game rules: castling, en passant, promotions, threefold repetition,
  fifty-move rule, insufficient material, checkmate and stalemate.
- FEN input and output; SAN and UCI move input and output.
- Iterative-deepening principal variation search with a transposition table,
  null-move pruning, late move reductions, check extension, killer and history
  move ordering and a quiescence search.
- Evaluation from the Simplified Evaluation Function tables with a tapered
  king, bishop pair, rook file and pawn structure terms.
- UCI protocol with clock management and `stop` during search.
- Command line: `play`, `analyse`, `perft` (with `--divide`) and `bench`.
- CI on Linux, Windows and macOS (Python 3.11 to 3.14), a deep-perft job,
  wheel smoke tests and releases with build provenance attestations.

[Unreleased]: https://github.com/Abolfazlrwm/ChessAIPro/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Abolfazlrwm/ChessAIPro/releases/tag/v0.1.0
