import random

import pytest

from chessaipro.board import (
    START_FEN,
    Board,
    IllegalMoveError,
    move_to_uci,
    parse_square,
    square_name,
)

KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"


@pytest.mark.parametrize(
    "fen",
    [
        START_FEN,
        KIWIPETE,
        "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
        "rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3",
        "4k3/8/8/8/8/8/8/4K2R b K - 12 40",
    ],
)
def test_fen_round_trip(fen: str) -> None:
    assert Board(fen).fen() == fen


@pytest.mark.parametrize(
    "fen",
    [
        "8/8/8/8/8/8/8/8 w - - 0 1",  # no kings
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP w KQkq - 0 1",  # seven ranks
        "rnbqkbnr/pppppppp/9/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",  # nine files
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR x KQkq - 0 1",  # bad side
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkx - 0 1",  # bad castling
    ],
)
def test_invalid_fen_is_rejected(fen: str) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 - the message varies by field
        Board(fen)


def test_castling_rights_without_rooks_are_dropped() -> None:
    assert Board("4k3/8/8/8/8/8/8/4K3 w KQkq - 0 1").fen().split()[2] == "-"


def test_square_names() -> None:
    assert square_name(parse_square("e4")) == "e4"
    assert parse_square("a1") == 0
    assert parse_square("h8") == 0x77
    with pytest.raises(ValueError):  # noqa: PT011
        parse_square("i9")


def test_random_games_keep_hash_and_undo_consistent() -> None:
    generator = random.Random(2026)
    for fen in (START_FEN, KIWIPETE):
        board = Board(fen)
        snapshots = []
        for _ in range(120):
            moves = board.legal_moves()
            if not moves:
                break
            snapshots.append((board.fen(), board.zobrist))
            board.make_move(generator.choice(moves))
            assert board.zobrist == board.compute_zobrist()
        while snapshots:
            board.unmake_move()
            assert (board.fen(), board.zobrist) == snapshots.pop()


def test_en_passant_capture_that_exposes_the_king_is_illegal() -> None:
    # Capturing d6 would remove both pawns from the fifth rank and expose the
    # white king on a5 to the rook on h5.
    board = Board("8/8/8/KPp4r/8/8/8/4k3 w - c6 0 2")
    assert "b5c6" not in [move_to_uci(move) for move in board.legal_moves()]
    board = Board("8/8/8/1Pp4K/8/8/8/4k3 w - c6 0 2")
    assert "b5c6" in [move_to_uci(move) for move in board.legal_moves()]


def test_castling_through_attacked_square_is_illegal() -> None:
    # The rook on f2 attacks f1, which the king crosses when castling short.
    board = Board("4k3/8/8/8/8/8/5r2/R3K2R w KQ - 0 1")
    moves = {move_to_uci(move) for move in board.legal_moves()}
    assert "e1g1" not in moves
    assert "e1c1" in moves
    # A king in check may not castle at all.
    board = Board("4k3/8/8/8/8/8/4r3/R3K2R w KQ - 0 1")
    moves = {move_to_uci(move) for move in board.legal_moves()}
    assert not {"e1g1", "e1c1"} & moves
    board = Board("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1")
    moves = {move_to_uci(move) for move in board.legal_moves()}
    assert {"e1g1", "e1c1"} <= moves


def test_promotions_are_generated_for_every_piece() -> None:
    board = Board("8/P6k/8/8/8/8/8/4K3 w - - 0 1")
    moves = {move_to_uci(move) for move in board.legal_moves()}
    assert {"a7a8q", "a7a8r", "a7a8b", "a7a8n"} <= moves


@pytest.mark.parametrize(
    ("fen", "uci", "san"),
    [
        (START_FEN, "e2e4", "e4"),
        (START_FEN, "g1f3", "Nf3"),
        (KIWIPETE, "e1g1", "O-O"),
        (KIWIPETE, "e1c1", "O-O-O"),
        ("4k3/8/8/8/8/2N3N1/8/4K3 w - - 0 1", "c3e4", "Nce4"),
        ("4k3/8/8/8/2N5/8/2N5/4K3 w - - 0 1", "c4e3", "N4e3"),
        ("8/P6k/8/8/8/8/8/4K3 w - - 0 1", "a7a8q", "a8=Q"),
        ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2", "e5d6", "exd6"),
        ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "h5f7", "Qxf7#"),
        ("4k3/8/8/8/8/8/8/R3K3 w Q - 0 1", "a1a8", "Ra8+"),
    ],
)
def test_san(fen: str, uci: str, san: str) -> None:
    board = Board(fen)
    move = board.parse_uci(uci)
    assert board.san(move) == san
    assert board.parse_san(san) == move
    assert board.parse_move(san) == move
    assert board.parse_move(uci) == move


def test_illegal_moves_are_rejected() -> None:
    board = Board()
    with pytest.raises(IllegalMoveError):
        board.parse_uci("e2e5")
    with pytest.raises(IllegalMoveError):
        board.parse_san("Ke2")
    with pytest.raises(IllegalMoveError):
        board.parse_move("castle")


def test_checkmate_and_stalemate() -> None:
    assert Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3").outcome() == "0-1"
    assert Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").outcome() == "1/2-1/2"
    assert Board().outcome() is None


@pytest.mark.parametrize(
    ("fen", "insufficient"),
    [
        ("8/8/8/4k3/8/8/8/4K3 w - - 0 1", True),
        ("8/8/8/4k3/8/8/8/4KN2 w - - 0 1", True),
        ("8/8/8/4k3/8/8/8/2B1KB2 w - - 0 1", False),
        ("8/8/2b5/4k3/8/8/8/4KB2 w - - 0 1", True),  # f1 and c6 are both light squares
        ("8/8/3b4/4k3/8/8/8/4KB2 w - - 0 1", False),  # opposite colours: a helpmate exists
        ("8/8/8/4k3/8/8/8/4KR2 w - - 0 1", False),
        ("8/8/8/4k3/8/8/4P3/4K3 w - - 0 1", False),
    ],
)
def test_insufficient_material(fen: str, insufficient: bool) -> None:
    assert Board(fen).is_insufficient_material() is insufficient


def test_fifty_move_rule() -> None:
    assert Board("8/8/8/4k3/8/8/4R3/4K3 w - - 100 80").outcome() == "1/2-1/2"
    assert Board("8/8/8/4k3/8/8/4R3/4K3 w - - 99 80").outcome() is None


def test_threefold_repetition() -> None:
    board = Board()
    for text in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
        assert board.outcome() is None
        board.push_uci(text)
    assert board.repetition_count() == 3
    assert board.outcome() == "1/2-1/2"


def test_copy_is_independent() -> None:
    board = Board()
    clone = board.copy()
    clone.push_uci("e2e4")
    assert board.fen() == START_FEN
    assert clone.fen() != START_FEN
