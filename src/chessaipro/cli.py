"""Command line: UCI mode (default), terminal play, analysis, perft and bench."""

from __future__ import annotations

import argparse
import sys
import time

from chessaipro import __version__
from chessaipro.board import START_FEN, Board, IllegalMoveError, divide, perft
from chessaipro.search import Limits, Searcher, SearchInfo, format_score
from chessaipro.uci import run as run_uci

# Positions used by ``bench``: opening, middlegame tactics, endgame.
BENCH_POSITIONS = (
    START_FEN,
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
    "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chessaipro",
        description="ChessAIPro: a UCI chess engine in pure Python. Without a command it speaks UCI.",
    )
    parser.add_argument("--version", action="version", version=f"ChessAIPro {__version__}")
    commands = parser.add_subparsers(dest="command")

    commands.add_parser("uci", help="speak the UCI protocol on stdin/stdout (default)")

    play = commands.add_parser("play", help="play a game in the terminal")
    play.add_argument("--color", choices=("white", "black"), default="white", help="your colour")
    play.add_argument("--movetime", type=int, default=2000, help="engine thinking time per move in ms")
    play.add_argument("--fen", default=START_FEN, help="start from this position")

    analyse = commands.add_parser("analyse", help="search one position and print the best line")
    analyse.add_argument("--fen", default=START_FEN)
    analyse.add_argument("--depth", type=int, default=None)
    analyse.add_argument("--movetime", type=int, default=None, help="time limit in ms")

    perft_parser = commands.add_parser("perft", help="count leaf nodes of the move tree (generator test)")
    perft_parser.add_argument("depth", type=int)
    perft_parser.add_argument("--fen", default=START_FEN)
    perft_parser.add_argument("--divide", action="store_true", help="print the count below each root move")

    bench = commands.add_parser("bench", help="fixed-depth search over a position set (nodes and speed)")
    bench.add_argument("--depth", type=int, default=4)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _build_parser().parse_args(argv)
    command = arguments.command or "uci"
    if command == "uci":
        run_uci()
        return 0
    if command == "perft":
        return _perft(arguments.fen, arguments.depth, arguments.divide)
    if command == "bench":
        return _bench(arguments.depth)
    if command == "analyse":
        return _analyse(arguments.fen, arguments.depth, arguments.movetime)
    if command == "play":
        return _play(arguments.fen, arguments.color, arguments.movetime)
    return 2


def _perft(fen: str, depth: int, show_divide: bool) -> int:
    board = Board(fen)
    start = time.perf_counter()
    if show_divide:
        counts = divide(board, depth)
        for move, count in sorted(counts.items()):
            print(f"{move}: {count}")
        total = sum(counts.values())
    else:
        total = perft(board, depth)
    elapsed = time.perf_counter() - start
    print(f"perft {depth}: {total} nodes in {elapsed:.2f} s ({total / max(elapsed, 1e-9):,.0f} nodes/s)")
    return 0


def _bench(depth: int) -> int:
    searcher = Searcher()
    total_nodes = 0
    start = time.perf_counter()
    for fen in BENCH_POSITIONS:
        searcher.clear()
        board = Board(fen)
        result = searcher.search(board, Limits(depth=depth))
        total_nodes += result.nodes
        best = board.san(result.best_move) if result.best_move is not None else "-"
        print(f"{result.nodes:>9} nodes  {format_score(result.score):>10}  {best:<7} {fen}")
    elapsed = time.perf_counter() - start
    print(f"bench depth {depth}: {total_nodes} nodes, {elapsed:.2f} s, {total_nodes / max(elapsed, 1e-9):,.0f} nodes/s")
    return 0


def _line_in_san(board: Board, moves: list[int]) -> str:
    probe = board.copy()
    parts: list[str] = []
    for move in moves:
        if move not in probe.legal_moves():
            break
        prefix = (
            f"{probe.fullmove_number}." if probe.side == 0 else (f"{probe.fullmove_number}..." if not parts else "")
        )
        parts.append(f"{prefix}{probe.san(move)}")
        probe.make_move(move)
    return " ".join(parts)


def _analyse(fen: str, depth: int | None, movetime: int | None) -> int:
    board = Board(fen)
    limits = Limits(depth=depth, movetime_ms=movetime)
    if depth is None and movetime is None:
        limits.depth = 5

    def report(info: SearchInfo) -> None:
        print(
            f"depth {info.depth:>2}  {format_score(info.score):>10}  "
            f"nodes {info.nodes:>8}  {_line_in_san(board, info.pv)}"
        )

    result = Searcher().search(board, limits, report)
    if result.best_move is None:
        print("no legal moves:", board.outcome())
        return 0
    print(f"bestmove {board.san(result.best_move)}")
    return 0


def _play(fen: str, color: str, movetime: int) -> int:
    board = Board(fen)
    searcher = Searcher()
    human = 0 if color == "white" else 8
    print("Enter moves in SAN (Nf3, O-O, exd5) or UCI (g1f3). Commands: undo, fen, quit.")
    while board.outcome() is None:
        print()
        print(board.ascii(flip=human == 8))
        if board.side == human:
            try:
                text = input("your move> ").strip()
            except EOFError:
                return 0
            if text in ("quit", "exit"):
                return 0
            if text == "fen":
                print(board.fen())
                continue
            if text == "undo":
                if board.ply >= 2:
                    board.unmake_move()
                    board.unmake_move()
                continue
            try:
                move = board.parse_move(text)
            except IllegalMoveError:
                print(f"illegal move: {text}")
                continue
            board.make_move(move)
        else:
            result = searcher.search(board, Limits(movetime_ms=movetime, soft_time_ms=movetime // 2))
            assert result.best_move is not None
            print(f"engine plays {board.san(result.best_move)}  ({format_score(result.score)}, depth {result.depth})")
            board.make_move(result.best_move)
    print()
    print(board.ascii(flip=human == 8))
    print("result:", board.outcome())
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
