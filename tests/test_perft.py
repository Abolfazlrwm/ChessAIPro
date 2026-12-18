"""Move generator correctness against the standard perft positions.

Reference counts: Chessprogramming Wiki, "Perft Results". Every rule edge case
(castling through check, en passant discovered check, under-promotion, pins)
shows up in at least one of these trees.
"""

import pytest

from chessaipro.board import START_FEN, Board, divide, perft

KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
POSITION_3 = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"
POSITION_4 = "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1"
POSITION_4_MIRRORED = "r2q1rk1/pP1p2pp/Q4n2/bbp1p3/Np6/1B3NBn/pPPP1PPP/R3K2R b KQ - 0 1"
POSITION_5 = "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8"
POSITION_6 = "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10"

FAST_CASES = [
    (START_FEN, 1, 20),
    (START_FEN, 2, 400),
    (START_FEN, 3, 8902),
    (KIWIPETE, 1, 48),
    (KIWIPETE, 2, 2039),
    (POSITION_3, 1, 14),
    (POSITION_3, 2, 191),
    (POSITION_3, 3, 2812),
    (POSITION_3, 4, 43238),
    (POSITION_4, 1, 6),
    (POSITION_4, 2, 264),
    (POSITION_4, 3, 9467),
    (POSITION_4_MIRRORED, 3, 9467),
    (POSITION_5, 1, 44),
    (POSITION_5, 2, 1486),
    (POSITION_6, 1, 46),
    (POSITION_6, 2, 2079),
]

SLOW_CASES = [
    (START_FEN, 4, 197281),
    (START_FEN, 5, 4865609),
    (KIWIPETE, 3, 97862),
    (KIWIPETE, 4, 4085603),
    (POSITION_3, 5, 674624),
    (POSITION_4, 4, 422333),
    (POSITION_4_MIRRORED, 4, 422333),
    (POSITION_5, 3, 62379),
    (POSITION_5, 4, 2103487),
    (POSITION_6, 3, 89890),
    (POSITION_6, 4, 3894594),
]


@pytest.mark.parametrize(("fen", "depth", "expected"), FAST_CASES)
def test_perft(fen: str, depth: int, expected: int) -> None:
    assert perft(Board(fen), depth) == expected


@pytest.mark.slow
@pytest.mark.parametrize(("fen", "depth", "expected"), SLOW_CASES)
def test_perft_deep(fen: str, depth: int, expected: int) -> None:
    assert perft(Board(fen), depth) == expected


def test_perft_leaves_the_board_unchanged() -> None:
    board = Board(KIWIPETE)
    before = (board.fen(), board.zobrist)
    perft(board, 2)
    assert (board.fen(), board.zobrist) == before


def test_divide_sums_to_perft() -> None:
    board = Board(KIWIPETE)
    counts = divide(board, 2)
    assert len(counts) == 48
    assert sum(counts.values()) == 2039
    assert counts["e1g1"] == 43  # castling kingside
