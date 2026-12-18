"""Sanity gauntlet: ChessAIPro against a uniformly random mover.

This is a smoke test for the search and the game-termination rules, not a
strength rating: any working engine should win every game. Usage:

    python scripts/random_gauntlet.py --games 20 --movetime 100
"""

from __future__ import annotations

import argparse
import random
from collections import Counter

from chessaipro.board import WHITE, Board
from chessaipro.search import Limits, Searcher


def play_game(engine_color: int, movetime_ms: int, seed: int, max_plies: int = 300) -> str:
    board = Board()
    searcher = Searcher()
    generator = random.Random(seed)
    while board.outcome() is None and board.ply < max_plies:
        if board.side == engine_color:
            result = searcher.search(board, Limits(movetime_ms=movetime_ms, soft_time_ms=movetime_ms // 2))
            assert result.best_move is not None
            board.make_move(result.best_move)
        else:
            board.make_move(generator.choice(board.legal_moves()))
    outcome = board.outcome() or "1/2-1/2"
    if outcome == "1/2-1/2":
        return "draw"
    engine_won = (outcome == "1-0") == (engine_color == WHITE)
    return "win" if engine_won else "loss"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--movetime", type=int, default=100, help="engine time per move in ms")
    arguments = parser.parse_args()
    results: Counter[str] = Counter()
    for game in range(arguments.games):
        color = WHITE if game % 2 == 0 else 8
        outcome = play_game(color, arguments.movetime, seed=game)
        results[outcome] += 1
        print(f"game {game + 1:>2} engine={'white' if color == WHITE else 'black'}: {outcome}", flush=True)
    print(f"wins {results['win']}, draws {results['draw']}, losses {results['loss']}")


if __name__ == "__main__":
    main()
