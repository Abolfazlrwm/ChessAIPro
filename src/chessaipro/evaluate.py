"""Static evaluation: material, piece-square tables and a few structural terms.

The piece values and piece-square tables are Tomasz Michniewski's
"Simplified Evaluation Function" (Chessprogramming Wiki). The king uses its
middlegame table while there is material to attack it and blends into the
endgame table as pieces come off, which keeps the king sheltered early and
centralised late. Scores are in centipawns from the side to move's view.
"""

from __future__ import annotations

from chessaipro.board import BISHOP, BLACK, KING, KNIGHT, PAWN, QUEEN, ROOK, VALID_SQUARES, WHITE, Board

PIECE_VALUES = {PAWN: 100, KNIGHT: 320, BISHOP: 330, ROOK: 500, QUEEN: 900, KING: 0}

# Tables are written from White's point of view with a8 first, as printed in
# the source; ``_to_0x88`` re-indexes them for both colours.
_PAWN = (
    0, 0, 0, 0, 0, 0, 0, 0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
    5, 5, 10, 25, 25, 10, 5, 5,
    0, 0, 0, 20, 20, 0, 0, 0,
    5, -5, -10, 0, 0, -10, -5, 5,
    5, 10, 10, -20, -20, 10, 10, 5,
    0, 0, 0, 0, 0, 0, 0, 0,
)  # fmt: skip
_KNIGHT = (
    -50, -40, -30, -30, -30, -30, -40, -50,
    -40, -20, 0, 0, 0, 0, -20, -40,
    -30, 0, 10, 15, 15, 10, 0, -30,
    -30, 5, 15, 20, 20, 15, 5, -30,
    -30, 0, 15, 20, 20, 15, 0, -30,
    -30, 5, 10, 15, 15, 10, 5, -30,
    -40, -20, 0, 5, 5, 0, -20, -40,
    -50, -40, -30, -30, -30, -30, -40, -50,
)  # fmt: skip
_BISHOP = (
    -20, -10, -10, -10, -10, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 10, 10, 5, 0, -10,
    -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10,
    -10, 10, 10, 10, 10, 10, 10, -10,
    -10, 5, 0, 0, 0, 0, 5, -10,
    -20, -10, -10, -10, -10, -10, -10, -20,
)  # fmt: skip
_ROOK = (
    0, 0, 0, 0, 0, 0, 0, 0,
    5, 10, 10, 10, 10, 10, 10, 5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    0, 0, 0, 5, 5, 0, 0, 0,
)  # fmt: skip
_QUEEN = (
    -20, -10, -10, -5, -5, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 5, 5, 5, 0, -10,
    -5, 0, 5, 5, 5, 5, 0, -5,
    0, 0, 5, 5, 5, 5, 0, -5,
    -10, 5, 5, 5, 5, 5, 0, -10,
    -10, 0, 5, 0, 0, 0, 0, -10,
    -20, -10, -10, -5, -5, -10, -10, -20,
)  # fmt: skip
_KING_MIDDLEGAME = (
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
)  # fmt: skip
_KING_ENDGAME = (
    -50, -40, -30, -20, -20, -30, -40, -50,
    -30, -20, -10, 0, 0, -10, -20, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -30, 0, 0, 0, 0, -30, -30,
    -50, -30, -30, -30, -30, -30, -30, -50,
)  # fmt: skip

BISHOP_PAIR_BONUS = 30
ROOK_OPEN_FILE_BONUS = 15
ROOK_HALF_OPEN_FILE_BONUS = 8
DOUBLED_PAWN_PENALTY = 12
ISOLATED_PAWN_PENALTY = 10
PASSED_PAWN_BONUS_BY_RANK = (0, 5, 10, 20, 35, 60, 100, 0)  # relative rank 0..7
TEMPO_BONUS = 10

# Game phase: 24 with all minor and major pieces on the board, 0 without.
_PHASE_WEIGHTS = {KNIGHT: 1, BISHOP: 1, ROOK: 2, QUEEN: 4}
_MAX_PHASE = 24


def _to_0x88(table: tuple[int, ...], color: int) -> list[int]:
    """Re-index an a8-first table to 0x88 squares for ``color``."""
    result = [0] * 128
    for square in VALID_SQUARES:
        rank, file = square >> 4, square & 7
        row = 7 - rank if color == WHITE else rank
        result[square] = table[row * 8 + file]
    return result


_TABLES = {
    piece_type: {color: _to_0x88(table, color) for color in (WHITE, BLACK)}
    for piece_type, table in (
        (PAWN, _PAWN),
        (KNIGHT, _KNIGHT),
        (BISHOP, _BISHOP),
        (ROOK, _ROOK),
        (QUEEN, _QUEEN),
    )
}
_KING_TABLES = {color: (_to_0x88(_KING_MIDDLEGAME, color), _to_0x88(_KING_ENDGAME, color)) for color in (WHITE, BLACK)}


def evaluate(board: Board) -> int:
    """Return the static score of ``board`` in centipawns for the side to move."""
    squares = board.squares
    score = [0, 0]  # index 0 = White, 1 = Black
    phase = 0
    bishops = [0, 0]
    pawn_files: list[list[int]] = [[0] * 8, [0] * 8]
    pawns: list[list[int]] = [[], []]
    rooks: list[list[int]] = [[], []]

    for square in VALID_SQUARES:
        piece = squares[square]
        if not piece:
            continue
        piece_type = piece & 7
        color = piece & 8
        side = color >> 3
        if piece_type == KING:
            continue
        score[side] += PIECE_VALUES[piece_type] + _TABLES[piece_type][color][square]
        if piece_type == PAWN:
            pawn_files[side][square & 7] += 1
            pawns[side].append(square)
        else:
            phase += _PHASE_WEIGHTS[piece_type]
            if piece_type == BISHOP:
                bishops[side] += 1
            elif piece_type == ROOK:
                rooks[side].append(square)

    phase = min(phase, _MAX_PHASE)
    for color in (WHITE, BLACK):
        side = color >> 3
        middlegame, endgame = _KING_TABLES[color]
        king = board.king_square[color]
        score[side] += (middlegame[king] * phase + endgame[king] * (_MAX_PHASE - phase)) // _MAX_PHASE
        if bishops[side] >= 2:
            score[side] += BISHOP_PAIR_BONUS

        own_files, enemy_files = pawn_files[side], pawn_files[1 - side]
        for file in range(8):
            count = own_files[file]
            if count > 1:
                score[side] -= DOUBLED_PAWN_PENALTY * (count - 1)
            if count:
                left = own_files[file - 1] if file > 0 else 0
                right = own_files[file + 1] if file < 7 else 0
                if not left and not right:
                    score[side] -= ISOLATED_PAWN_PENALTY * count
        for rook in rooks[side]:
            file = rook & 7
            if not own_files[file]:
                score[side] += ROOK_OPEN_FILE_BONUS if not enemy_files[file] else ROOK_HALF_OPEN_FILE_BONUS
        for pawn in pawns[side]:
            if _is_passed(pawn, color, pawns[1 - side]):
                rank = pawn >> 4
                relative = rank if color == WHITE else 7 - rank
                score[side] += PASSED_PAWN_BONUS_BY_RANK[relative]

    white_view = score[0] - score[1]
    side_view = white_view if board.side == WHITE else -white_view
    return side_view + TEMPO_BONUS


def _is_passed(pawn: int, color: int, enemy_pawns: list[int]) -> bool:
    file, rank = pawn & 7, pawn >> 4
    for enemy in enemy_pawns:
        enemy_file, enemy_rank = enemy & 7, enemy >> 4
        if abs(enemy_file - file) > 1:
            continue
        if (color == WHITE and enemy_rank > rank) or (color == BLACK and enemy_rank < rank):
            return False
    return True
