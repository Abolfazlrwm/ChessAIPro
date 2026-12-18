"""Board representation, legal move generation and game rules.

The board is a 0x88 mailbox: square ``index = 16 * rank + file`` with rank 0
being White's back rank. ``index & 0x88`` is non-zero for off-board indices,
which makes ray generation a single bit test per step.

Pieces are small integers: the low three bits hold the piece type (pawn = 1
... king = 6) and bit 3 holds the colour (0 = White, 8 = Black).

Moves are encoded as integers (see :func:`encode_move`) so that move lists,
killer tables and the transposition table stay cheap in pure Python.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

WHITE = 0
BLACK = 8

PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6
EMPTY = 0

PIECE_SYMBOLS = {PAWN: "p", KNIGHT: "n", BISHOP: "b", ROOK: "r", QUEEN: "q", KING: "k"}
SYMBOL_TO_TYPE = {symbol: piece_type for piece_type, symbol in PIECE_SYMBOLS.items()}

# Castling-right bits.
WHITE_KINGSIDE, WHITE_QUEENSIDE, BLACK_KINGSIDE, BLACK_QUEENSIDE = 1, 2, 4, 8

# Move flags.
FLAG_EN_PASSANT = 1
FLAG_CASTLE = 2
FLAG_DOUBLE_PUSH = 4

KNIGHT_OFFSETS = (33, 31, 18, 14, -14, -18, -31, -33)
BISHOP_DIRECTIONS = (15, 17, -15, -17)
ROOK_DIRECTIONS = (1, -1, 16, -16)
KING_OFFSETS = BISHOP_DIRECTIONS + ROOK_DIRECTIONS

VALID_SQUARES = tuple(square for square in range(128) if not square & 0x88)

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

# Clearing masks: a move from or to one of these squares removes rights.
_CASTLING_MASK = [15] * 128
_CASTLING_MASK[0x00] = 15 & ~WHITE_QUEENSIDE  # a1
_CASTLING_MASK[0x07] = 15 & ~WHITE_KINGSIDE  # h1
_CASTLING_MASK[0x04] = 15 & ~(WHITE_KINGSIDE | WHITE_QUEENSIDE)  # e1
_CASTLING_MASK[0x70] = 15 & ~BLACK_QUEENSIDE  # a8
_CASTLING_MASK[0x77] = 15 & ~BLACK_KINGSIDE  # h8
_CASTLING_MASK[0x74] = 15 & ~(BLACK_KINGSIDE | BLACK_QUEENSIDE)  # e8


def square_name(square: int) -> str:
    """Return the algebraic name of a 0x88 square, e.g. ``0x04 -> "e1"``."""
    return "abcdefgh"[square & 7] + str((square >> 4) + 1)


def parse_square(name: str) -> int:
    """Return the 0x88 index of an algebraic square name such as ``"e4"``."""
    if len(name) != 2 or name[0] not in "abcdefgh" or name[1] not in "12345678":
        raise ValueError(f"invalid square: {name!r}")
    return (int(name[1]) - 1) * 16 + "abcdefgh".index(name[0])


def encode_move(from_square: int, to_square: int, promotion: int = 0, flags: int = 0) -> int:
    """Pack a move into an integer: 7 bits from, 7 bits to, 3 bits promotion, flags."""
    return from_square | (to_square << 7) | (promotion << 14) | (flags << 17)


def move_from(move: int) -> int:
    return move & 0x7F


def move_to(move: int) -> int:
    return (move >> 7) & 0x7F


def move_promotion(move: int) -> int:
    return (move >> 14) & 0x7


def move_flags(move: int) -> int:
    return move >> 17


def move_to_uci(move: int) -> str:
    """Return the UCI form of a move, e.g. ``e7e8q``."""
    promotion = move_promotion(move)
    suffix = PIECE_SYMBOLS[promotion] if promotion else ""
    return square_name(move_from(move)) + square_name(move_to(move)) + suffix


def _build_zobrist_keys() -> tuple[list[list[int]], int, list[int], list[int]]:
    generator = random.Random(0x5EED_C4E5)
    piece_keys = [[generator.getrandbits(64) for _ in range(128)] for _ in range(16)]
    side_key = generator.getrandbits(64)
    castling_keys = [generator.getrandbits(64) for _ in range(16)]
    en_passant_keys = [generator.getrandbits(64) for _ in range(8)]
    return piece_keys, side_key, castling_keys, en_passant_keys


ZOBRIST_PIECES, ZOBRIST_SIDE, ZOBRIST_CASTLING, ZOBRIST_EN_PASSANT = _build_zobrist_keys()


@dataclass(slots=True)
class _Undo:
    move: int
    captured: int
    castling: int
    en_passant: int
    halfmove_clock: int
    zobrist: int


class IllegalMoveError(ValueError):
    """Raised when a move string does not denote a legal move in the position."""


class Board:
    """A chess position with make/unmake, legal move generation and game rules."""

    def __init__(self, fen: str = START_FEN) -> None:
        self.squares: list[int] = [EMPTY] * 128
        self.side = WHITE
        self.castling = 0
        self.en_passant = -1
        self.halfmove_clock = 0
        self.fullmove_number = 1
        self.king_square = [0, 0, 0, 0, 0, 0, 0, 0, 0]
        self.zobrist = 0
        self._undo: list[_Undo] = []
        self._history: list[int] = []
        self.set_fen(fen)

    # ------------------------------------------------------------------ FEN

    def set_fen(self, fen: str) -> None:
        """Load a position from Forsyth-Edwards Notation."""
        fields = fen.split()
        if len(fields) < 4:
            raise ValueError(f"FEN needs at least four fields: {fen!r}")
        placement, side, castling, en_passant = fields[:4]
        halfmove = fields[4] if len(fields) > 4 else "0"
        fullmove = fields[5] if len(fields) > 5 else "1"

        self.squares = [EMPTY] * 128
        ranks = placement.split("/")
        if len(ranks) != 8:
            raise ValueError(f"FEN placement needs eight ranks: {placement!r}")
        kings = {WHITE: 0, BLACK: 0}
        for rank_index, rank_text in enumerate(ranks):
            rank = 7 - rank_index
            file = 0
            for char in rank_text:
                if char.isdigit():
                    file += int(char)
                    continue
                if char.lower() not in SYMBOL_TO_TYPE or file > 7:
                    raise ValueError(f"invalid FEN placement: {placement!r}")
                color = WHITE if char.isupper() else BLACK
                piece_type = SYMBOL_TO_TYPE[char.lower()]
                square = rank * 16 + file
                self.squares[square] = color | piece_type
                if piece_type == KING:
                    kings[color] += 1
                    self.king_square[color] = square
                file += 1
            if file != 8:
                raise ValueError(f"FEN rank {rank_text!r} does not have eight files")
        if kings[WHITE] != 1 or kings[BLACK] != 1:
            raise ValueError("each side needs exactly one king")

        if side not in ("w", "b"):
            raise ValueError(f"invalid side to move: {side!r}")
        self.side = WHITE if side == "w" else BLACK

        self.castling = 0
        if castling != "-":
            for char in castling:
                bit = {"K": WHITE_KINGSIDE, "Q": WHITE_QUEENSIDE, "k": BLACK_KINGSIDE, "q": BLACK_QUEENSIDE}.get(char)
                if bit is None:
                    raise ValueError(f"invalid castling field: {castling!r}")
                self.castling |= bit
        self._drop_impossible_castling_rights()

        self.en_passant = -1 if en_passant == "-" else parse_square(en_passant)
        self.halfmove_clock = int(halfmove)
        self.fullmove_number = int(fullmove)
        self._undo = []
        self.zobrist = self.compute_zobrist()
        self._history = [self.zobrist]

    def _drop_impossible_castling_rights(self) -> None:
        required = (
            (WHITE_KINGSIDE, 0x04, WHITE | KING, 0x07, WHITE | ROOK),
            (WHITE_QUEENSIDE, 0x04, WHITE | KING, 0x00, WHITE | ROOK),
            (BLACK_KINGSIDE, 0x74, BLACK | KING, 0x77, BLACK | ROOK),
            (BLACK_QUEENSIDE, 0x74, BLACK | KING, 0x70, BLACK | ROOK),
        )
        for bit, king_square, king, rook_square, rook in required:
            if self.squares[king_square] != king or self.squares[rook_square] != rook:
                self.castling &= ~bit

    def fen(self) -> str:
        """Return the position in Forsyth-Edwards Notation."""
        rows = []
        for rank in range(7, -1, -1):
            row = ""
            empty = 0
            for file in range(8):
                piece = self.squares[rank * 16 + file]
                if piece == EMPTY:
                    empty += 1
                    continue
                if empty:
                    row += str(empty)
                    empty = 0
                symbol = PIECE_SYMBOLS[piece & 7]
                row += symbol.upper() if piece & 8 == WHITE else symbol
            if empty:
                row += str(empty)
            rows.append(row)
        castling = "".join(
            char
            for bit, char in (
                (WHITE_KINGSIDE, "K"),
                (WHITE_QUEENSIDE, "Q"),
                (BLACK_KINGSIDE, "k"),
                (BLACK_QUEENSIDE, "q"),
            )
            if self.castling & bit
        )
        en_passant = square_name(self.en_passant) if self.en_passant >= 0 else "-"
        side = "w" if self.side == WHITE else "b"
        return f"{'/'.join(rows)} {side} {castling or '-'} {en_passant} {self.halfmove_clock} {self.fullmove_number}"

    def copy(self) -> Board:
        """Return an independent copy of the position, including its history."""
        clone = Board.__new__(Board)
        clone.squares = self.squares[:]
        clone.side = self.side
        clone.castling = self.castling
        clone.en_passant = self.en_passant
        clone.halfmove_clock = self.halfmove_clock
        clone.fullmove_number = self.fullmove_number
        clone.king_square = self.king_square[:]
        clone.zobrist = self.zobrist
        clone._undo = list(self._undo)
        clone._history = self._history[:]
        return clone

    # -------------------------------------------------------------- hashing

    def _en_passant_hash_square(self) -> int:
        """Return the en passant square only if a pawn could actually capture there."""
        target = self.en_passant
        if target < 0:
            return -1
        if self.side == WHITE:
            pawn, origin = WHITE | PAWN, target - 16
        else:
            pawn, origin = BLACK | PAWN, target + 16
        for adjacent in (origin - 1, origin + 1):
            if not adjacent & 0x88 and self.squares[adjacent] == pawn:
                return target
        return -1

    def compute_zobrist(self) -> int:
        """Compute the Zobrist hash from scratch (used to verify incremental updates)."""
        key = 0
        for square in VALID_SQUARES:
            piece = self.squares[square]
            if piece:
                key ^= ZOBRIST_PIECES[piece][square]
        if self.side == BLACK:
            key ^= ZOBRIST_SIDE
        key ^= ZOBRIST_CASTLING[self.castling]
        en_passant = self._en_passant_hash_square()
        if en_passant >= 0:
            key ^= ZOBRIST_EN_PASSANT[en_passant & 7]
        return key

    # ------------------------------------------------------------- attacks

    def is_attacked(self, square: int, by_color: int) -> bool:
        """Return True if ``by_color`` attacks ``square``."""
        squares = self.squares
        if by_color == WHITE:
            pawn = WHITE | PAWN
            for origin in (square - 15, square - 17):
                if not origin & 0x88 and squares[origin] == pawn:
                    return True
        else:
            pawn = BLACK | PAWN
            for origin in (square + 15, square + 17):
                if not origin & 0x88 and squares[origin] == pawn:
                    return True
        knight = by_color | KNIGHT
        for offset in KNIGHT_OFFSETS:
            origin = square + offset
            if not origin & 0x88 and squares[origin] == knight:
                return True
        king = by_color | KING
        for offset in KING_OFFSETS:
            origin = square + offset
            if not origin & 0x88 and squares[origin] == king:
                return True
        bishop, rook, queen = by_color | BISHOP, by_color | ROOK, by_color | QUEEN
        for direction in BISHOP_DIRECTIONS:
            origin = square + direction
            while not origin & 0x88:
                piece = squares[origin]
                if piece:
                    if piece in (bishop, queen):
                        return True
                    break
                origin += direction
        for direction in ROOK_DIRECTIONS:
            origin = square + direction
            while not origin & 0x88:
                piece = squares[origin]
                if piece:
                    if piece in (rook, queen):
                        return True
                    break
                origin += direction
        return False

    def in_check(self, color: int | None = None) -> bool:
        """Return True if ``color`` (default: side to move) is in check."""
        color = self.side if color is None else color
        return self.is_attacked(self.king_square[color], color ^ BLACK)

    # ---------------------------------------------------- move generation

    def pseudo_legal_moves(self, captures_only: bool = False) -> list[int]:
        """Generate moves that obey piece movement but may leave the king in check."""
        moves: list[int] = []
        append = moves.append
        squares = self.squares
        us = self.side
        them = us ^ BLACK
        forward = 16 if us == WHITE else -16
        start_rank = 1 if us == WHITE else 6
        last_rank = 7 if us == WHITE else 0

        for square in VALID_SQUARES:
            piece = squares[square]
            if not piece or piece & 8 != us:
                continue
            piece_type = piece & 7
            if piece_type == PAWN:
                target = square + forward
                if not captures_only and not target & 0x88 and squares[target] == EMPTY:
                    if target >> 4 == last_rank:
                        for promotion in (QUEEN, ROOK, BISHOP, KNIGHT):
                            append(encode_move(square, target, promotion))
                    else:
                        append(encode_move(square, target))
                        double = target + forward
                        if square >> 4 == start_rank and squares[double] == EMPTY:
                            append(encode_move(square, double, 0, FLAG_DOUBLE_PUSH))
                elif captures_only and not target & 0x88 and squares[target] == EMPTY and target >> 4 == last_rank:
                    # Quiet queen promotions change the material balance; treat them as tactical.
                    append(encode_move(square, target, QUEEN))
                for capture in (target - 1, target + 1):
                    if capture & 0x88:
                        continue
                    victim = squares[capture]
                    if victim and victim & 8 == them:
                        if capture >> 4 == last_rank:
                            for promotion in (QUEEN, ROOK, BISHOP, KNIGHT):
                                append(encode_move(square, capture, promotion))
                        else:
                            append(encode_move(square, capture))
                    elif capture == self.en_passant:
                        append(encode_move(square, capture, 0, FLAG_EN_PASSANT))
            elif piece_type in (KNIGHT, KING):
                offsets = KNIGHT_OFFSETS if piece_type == KNIGHT else KING_OFFSETS
                for offset in offsets:
                    target = square + offset
                    if target & 0x88:
                        continue
                    victim = squares[target]
                    if victim == EMPTY:
                        if not captures_only:
                            append(encode_move(square, target))
                    elif victim & 8 == them:
                        append(encode_move(square, target))
            else:
                directions: tuple[int, ...]
                if piece_type == BISHOP:
                    directions = BISHOP_DIRECTIONS
                elif piece_type == ROOK:
                    directions = ROOK_DIRECTIONS
                else:
                    directions = KING_OFFSETS
                for direction in directions:
                    target = square + direction
                    while not target & 0x88:
                        victim = squares[target]
                        if victim == EMPTY:
                            if not captures_only:
                                append(encode_move(square, target))
                        else:
                            if victim & 8 == them:
                                append(encode_move(square, target))
                            break
                        target += direction

        if not captures_only:
            self._generate_castling(moves)
        return moves

    def _generate_castling(self, moves: list[int]) -> None:
        squares = self.squares
        if self.side == WHITE:
            king, them, rights = 0x04, BLACK, (WHITE_KINGSIDE, WHITE_QUEENSIDE)
        else:
            king, them, rights = 0x74, WHITE, (BLACK_KINGSIDE, BLACK_QUEENSIDE)
        if not self.castling & (rights[0] | rights[1]):
            return
        if self.is_attacked(king, them):
            return
        if (
            self.castling & rights[0]
            and squares[king + 1] == EMPTY
            and squares[king + 2] == EMPTY
            and not self.is_attacked(king + 1, them)
            and not self.is_attacked(king + 2, them)
        ):
            moves.append(encode_move(king, king + 2, 0, FLAG_CASTLE))
        if (
            self.castling & rights[1]
            and squares[king - 1] == EMPTY
            and squares[king - 2] == EMPTY
            and squares[king - 3] == EMPTY
            and not self.is_attacked(king - 1, them)
            and not self.is_attacked(king - 2, them)
        ):
            moves.append(encode_move(king, king - 2, 0, FLAG_CASTLE))

    def legal_moves(self) -> list[int]:
        """Return every legal move in the position."""
        legal = []
        us = self.side
        for move in self.pseudo_legal_moves():
            self.make_move(move)
            if not self.is_attacked(self.king_square[us], us ^ BLACK):
                legal.append(move)
            self.unmake_move()
        return legal

    def is_legal(self, move: int) -> bool:
        """Return True if ``move`` is legal in the current position."""
        return move in self.legal_moves()

    # ------------------------------------------------------ make / unmake

    def make_move(self, move: int) -> None:
        """Play ``move`` (assumed pseudo-legal) and push undo information."""
        squares = self.squares
        from_square = move & 0x7F
        to_square = (move >> 7) & 0x7F
        promotion = (move >> 14) & 0x7
        flags = move >> 17
        piece = squares[from_square]
        captured = squares[to_square]
        us = self.side
        zobrist = self.zobrist

        self._undo.append(_Undo(move, captured, self.castling, self.en_passant, self.halfmove_clock, zobrist))

        old_en_passant = self._en_passant_hash_square()
        if old_en_passant >= 0:
            zobrist ^= ZOBRIST_EN_PASSANT[old_en_passant & 7]
        zobrist ^= ZOBRIST_CASTLING[self.castling]

        # Move the piece.
        zobrist ^= ZOBRIST_PIECES[piece][from_square]
        squares[from_square] = EMPTY
        if captured:
            zobrist ^= ZOBRIST_PIECES[captured][to_square]
        placed = (us | promotion) if promotion else piece
        squares[to_square] = placed
        zobrist ^= ZOBRIST_PIECES[placed][to_square]

        if flags & FLAG_EN_PASSANT:
            victim_square = to_square - 16 if us == WHITE else to_square + 16
            victim = squares[victim_square]
            squares[victim_square] = EMPTY
            zobrist ^= ZOBRIST_PIECES[victim][victim_square]
        elif flags & FLAG_CASTLE:
            if to_square > from_square:
                rook_from, rook_to = from_square + 3, from_square + 1
            else:
                rook_from, rook_to = from_square - 4, from_square - 1
            rook = squares[rook_from]
            squares[rook_from] = EMPTY
            squares[rook_to] = rook
            zobrist ^= ZOBRIST_PIECES[rook][rook_from] ^ ZOBRIST_PIECES[rook][rook_to]

        if piece & 7 == KING:
            self.king_square[us] = to_square

        self.castling &= _CASTLING_MASK[from_square] & _CASTLING_MASK[to_square]
        zobrist ^= ZOBRIST_CASTLING[self.castling]

        if flags & FLAG_DOUBLE_PUSH:
            self.en_passant = (from_square + to_square) >> 1
        else:
            self.en_passant = -1

        if piece & 7 == PAWN or captured or flags & FLAG_EN_PASSANT:
            self.halfmove_clock = 0
        else:
            self.halfmove_clock += 1
        if us == BLACK:
            self.fullmove_number += 1

        self.side = us ^ BLACK
        zobrist ^= ZOBRIST_SIDE
        new_en_passant = self._en_passant_hash_square()
        if new_en_passant >= 0:
            zobrist ^= ZOBRIST_EN_PASSANT[new_en_passant & 7]
        self.zobrist = zobrist
        self._history.append(zobrist)

    def unmake_move(self) -> int:
        """Undo the last move and return it."""
        undo = self._undo.pop()
        self._history.pop()
        move = undo.move
        squares = self.squares
        from_square = move & 0x7F
        to_square = (move >> 7) & 0x7F
        promotion = (move >> 14) & 0x7
        flags = move >> 17

        self.side ^= BLACK
        us = self.side
        piece = squares[to_square]
        squares[from_square] = (us | PAWN) if promotion else piece
        squares[to_square] = undo.captured

        if flags & FLAG_EN_PASSANT:
            victim_square = to_square - 16 if us == WHITE else to_square + 16
            squares[victim_square] = (us ^ BLACK) | PAWN
        elif flags & FLAG_CASTLE:
            if to_square > from_square:
                rook_from, rook_to = from_square + 3, from_square + 1
            else:
                rook_from, rook_to = from_square - 4, from_square - 1
            squares[rook_from] = squares[rook_to]
            squares[rook_to] = EMPTY

        if piece & 7 == KING:
            self.king_square[us] = from_square

        self.castling = undo.castling
        self.en_passant = undo.en_passant
        self.halfmove_clock = undo.halfmove_clock
        if us == BLACK:
            self.fullmove_number -= 1
        self.zobrist = undo.zobrist
        return move

    def make_null_move(self) -> None:
        """Pass the turn (used by null-move pruning; never legal in a real game)."""
        self._undo.append(_Undo(0, EMPTY, self.castling, self.en_passant, self.halfmove_clock, self.zobrist))
        zobrist = self.zobrist
        old_en_passant = self._en_passant_hash_square()
        if old_en_passant >= 0:
            zobrist ^= ZOBRIST_EN_PASSANT[old_en_passant & 7]
        self.en_passant = -1
        self.side ^= BLACK
        zobrist ^= ZOBRIST_SIDE
        self.halfmove_clock += 1
        self.zobrist = zobrist
        self._history.append(zobrist)

    def unmake_null_move(self) -> None:
        undo = self._undo.pop()
        self._history.pop()
        self.side ^= BLACK
        self.en_passant = undo.en_passant
        self.halfmove_clock = undo.halfmove_clock
        self.zobrist = undo.zobrist

    @property
    def ply(self) -> int:
        """Number of moves made since the position was loaded."""
        return len(self._undo)

    @property
    def move_stack(self) -> list[int]:
        """Moves made since the position was loaded, oldest first."""
        return [undo.move for undo in self._undo]

    # ---------------------------------------------------------- game rules

    def is_capture(self, move: int) -> bool:
        return bool(self.squares[move_to(move)]) or bool(move_flags(move) & FLAG_EN_PASSANT)

    def repetition_count(self) -> int:
        """How often the current position occurred since the last irreversible move."""
        history = self._history
        count = 0
        # Only positions with the same side to move and within the halfmove window can repeat.
        lowest = max(0, len(history) - 1 - self.halfmove_clock)
        for index in range(len(history) - 1, lowest - 1, -2):
            if history[index] == self.zobrist:
                count += 1
        return count

    def is_repetition(self, times: int = 2) -> bool:
        """Return True if the current position occurred at least ``times`` times."""
        return self.repetition_count() >= times

    def is_insufficient_material(self) -> bool:
        """Return True if neither side can possibly mate (FIDE dead positions subset)."""
        minors: list[tuple[int, int]] = []
        for square in VALID_SQUARES:
            piece = self.squares[square]
            piece_type = piece & 7
            if not piece or piece_type == KING:
                continue
            if piece_type in (PAWN, ROOK, QUEEN):
                return False
            minors.append((piece_type, square))
        if len(minors) <= 1:
            return True
        if all(piece_type == BISHOP for piece_type, _ in minors):
            colors = {((square >> 4) + (square & 7)) & 1 for _, square in minors}
            return len(colors) == 1
        return False

    def outcome(self) -> str | None:
        """Return ``"1-0"``, ``"0-1"``, ``"1/2-1/2"`` or ``None`` if the game continues."""
        if not self.legal_moves():
            if self.in_check():
                return "0-1" if self.side == WHITE else "1-0"
            return "1/2-1/2"
        if self.halfmove_clock >= 100 or self.is_insufficient_material() or self.is_repetition(3):
            return "1/2-1/2"
        return None

    # -------------------------------------------------------- move parsing

    def parse_uci(self, text: str) -> int:
        """Return the legal move written in UCI notation (``e2e4``, ``e7e8q``)."""
        text = text.strip().lower()
        for move in self.legal_moves():
            if move_to_uci(move) == text:
                return move
        raise IllegalMoveError(f"illegal move {text!r} in {self.fen()}")

    def san(self, move: int) -> str:
        """Return the Standard Algebraic Notation of a legal move, with +/# suffix."""
        from_square, to_square = move_from(move), move_to(move)
        piece_type = self.squares[from_square] & 7
        flags = move_flags(move)
        if flags & FLAG_CASTLE:
            text = "O-O" if to_square > from_square else "O-O-O"
        else:
            capture = self.is_capture(move)
            if piece_type == PAWN:
                text = square_name(from_square)[0] + "x" if capture else ""
                text += square_name(to_square)
                if move_promotion(move):
                    text += "=" + PIECE_SYMBOLS[move_promotion(move)].upper()
            else:
                text = PIECE_SYMBOLS[piece_type].upper()
                rivals = [
                    other
                    for other in self.legal_moves()
                    if other != move
                    and move_to(other) == to_square
                    and self.squares[move_from(other)] & 7 == piece_type
                ]
                if rivals:
                    same_file = any(move_from(other) & 7 == from_square & 7 for other in rivals)
                    same_rank = any(move_from(other) >> 4 == from_square >> 4 for other in rivals)
                    name = square_name(from_square)
                    if not same_file:
                        text += name[0]
                    elif not same_rank:
                        text += name[1]
                    else:
                        text += name
                if capture:
                    text += "x"
                text += square_name(to_square)
        self.make_move(move)
        if self.in_check():
            text += "#" if not self.legal_moves() else "+"
        self.unmake_move()
        return text

    def parse_san(self, text: str) -> int:
        """Return the legal move written in SAN (``Nf3``, ``exd5``, ``O-O``, ``e8=Q``)."""
        wanted = text.strip().replace("0-0-0", "O-O-O").replace("0-0", "O-O").rstrip("+#!?")
        for move in self.legal_moves():
            if self.san(move).rstrip("+#") == wanted:
                return move
        raise IllegalMoveError(f"illegal or ambiguous move {text!r} in {self.fen()}")

    def parse_move(self, text: str) -> int:
        """Accept either UCI or SAN notation."""
        try:
            return self.parse_uci(text)
        except IllegalMoveError:
            return self.parse_san(text)

    def push_uci(self, text: str) -> int:
        move = self.parse_uci(text)
        self.make_move(move)
        return move

    # ----------------------------------------------------------- display

    def ascii(self, flip: bool = False) -> str:
        """Return a small text diagram of the board."""
        lines = []
        ranks = range(8) if flip else range(7, -1, -1)
        files = list(range(7, -1, -1)) if flip else list(range(8))
        for rank in ranks:
            cells = []
            for file in files:
                piece = self.squares[rank * 16 + file]
                if piece:
                    symbol = PIECE_SYMBOLS[piece & 7]
                    cells.append(symbol.upper() if piece & 8 == WHITE else symbol)
                else:
                    cells.append(".")
            lines.append(f"{rank + 1}  " + " ".join(cells))
        lines.append("   " + " ".join("abcdefgh"[file] for file in files))
        return "\n".join(lines)


def perft(board: Board, depth: int) -> int:
    """Count leaf nodes of the legal move tree to ``depth`` (move generator test)."""
    if depth == 0:
        return 1
    us = board.side
    them = us ^ BLACK
    nodes = 0
    for move in board.pseudo_legal_moves():
        board.make_move(move)
        if not board.is_attacked(board.king_square[us], them):
            nodes += 1 if depth == 1 else perft(board, depth - 1)
        board.unmake_move()
    return nodes


def divide(board: Board, depth: int) -> dict[str, int]:
    """Per-root-move perft counts, the standard tool for locating generator bugs."""
    counts = {}
    for move in board.legal_moves():
        board.make_move(move)
        counts[move_to_uci(move)] = perft(board, depth - 1)
        board.unmake_move()
    return counts
