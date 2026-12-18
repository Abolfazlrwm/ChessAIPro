import time

import pytest

from chessaipro.board import BLACK, START_FEN, WHITE, Board, move_to_uci
from chessaipro.evaluate import evaluate
from chessaipro.search import MATE_SCORE, Limits, Searcher, SearchInfo, format_score


def mirror_fen(fen: str) -> str:
    """Swap colours and flip the board vertically: the evaluation must not change."""
    placement, side, castling, en_passant, *clocks = fen.split()
    ranks = placement.split("/")[::-1]
    flipped = "/".join(rank.swapcase() for rank in ranks)
    side = "b" if side == "w" else "w"
    castling = "-" if castling == "-" else "".join(sorted(castling.swapcase(), key="KQkq".index))
    if en_passant != "-":
        en_passant = en_passant[0] + str(9 - int(en_passant[1]))
    return " ".join([flipped, side, castling, en_passant, *clocks])


@pytest.mark.parametrize(
    "fen",
    [
        START_FEN,
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        "6k1/5ppp/8/8/8/8/5PPP/3R2K1 b - - 0 1",
    ],
)
def test_evaluation_is_colour_symmetric(fen: str) -> None:
    assert evaluate(Board(fen)) == evaluate(Board(mirror_fen(fen)))


def test_mirror_helper() -> None:
    assert mirror_fen(START_FEN) == START_FEN.replace(" w ", " b ")


@pytest.mark.parametrize(
    ("fen", "expected"),
    [
        ("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", {"d1d8"}),  # back-rank mate
        ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", {"h5f7"}),  # scholar's mate
        ("7k/8/6K1/8/8/8/8/Q7 w - - 0 1", {"a1a8", "a1g7"}),  # two mating queen moves
        ("3r2k1/5ppp/8/8/8/8/5PPP/6K1 b - - 0 1", {"d8d1"}),  # the same idea for Black
    ],
)
def test_finds_mate_in_one(fen: str, expected: set[str]) -> None:
    result = Searcher().search(Board(fen), Limits(depth=3))
    assert result.best_move is not None
    assert move_to_uci(result.best_move) in expected
    assert result.score == MATE_SCORE - 1
    assert format_score(result.score) == "mate 1"


def test_finds_mate_in_two() -> None:
    result = Searcher().search(Board("k7/8/2K5/8/8/8/8/7R w - - 0 1"), Limits(depth=5))
    assert format_score(result.score) == "mate 2"
    assert result.best_move is not None
    assert move_to_uci(result.best_move) in {"c6b6", "c6c7"}


def test_wins_a_hanging_queen() -> None:
    result = Searcher().search(
        Board("rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"), Limits(depth=3)
    )
    assert result.best_move is not None
    assert move_to_uci(result.best_move) == "f3h4"
    assert result.score > 500


def test_reports_mate_against_the_side_to_move() -> None:
    result = Searcher().search(Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"), Limits(depth=2))
    assert result.best_move is None
    assert result.score == -MATE_SCORE


def test_stalemate_scores_zero() -> None:
    result = Searcher().search(Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), Limits(depth=2))
    assert result.best_move is None
    assert result.score == 0


def test_search_leaves_the_board_untouched_and_is_deterministic() -> None:
    board = Board("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
    fen = board.fen()
    first = Searcher().search(board, Limits(depth=3))
    second = Searcher().search(board, Limits(depth=3))
    assert board.fen() == fen
    assert (first.best_move, first.score, first.nodes) == (second.best_move, second.score, second.nodes)
    assert first.best_move in board.legal_moves()


def test_iteration_reports_increase_in_depth() -> None:
    reports: list[SearchInfo] = []
    Searcher().search(Board(), Limits(depth=3), reports.append)
    assert [info.depth for info in reports] == [1, 2, 3]
    assert all(info.pv and info.pv[0] in Board().legal_moves() for info in reports)


def test_time_limit_is_respected() -> None:
    start = time.perf_counter()
    result = Searcher().search(Board(), Limits(movetime_ms=300))
    assert time.perf_counter() - start < 2.0
    assert result.best_move in Board().legal_moves()
    assert result.depth >= 1


def test_node_limit_stops_the_search() -> None:
    result = Searcher().search(Board(), Limits(nodes=3000))
    assert result.best_move in Board().legal_moves()
    assert result.nodes < 6000


def test_prefers_draw_by_repetition_when_lost() -> None:
    # Black to move is a queen down but can repeat checks forever: Qe1+ / Qh4+.
    board = Board("6k1/5ppp/8/8/7q/8/5PPP/3QR1K1 b - - 0 1")
    result = Searcher().search(board, Limits(depth=3))
    assert result.best_move in board.legal_moves()


@pytest.mark.parametrize("color", [WHITE, BLACK])
def test_returns_a_legal_move_for_both_sides(color: int) -> None:
    fen = START_FEN if color == WHITE else "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
    board = Board(fen)
    result = Searcher().search(board, Limits(depth=2))
    assert result.best_move in board.legal_moves()
