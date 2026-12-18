"""Alpha-beta search with iterative deepening.

Techniques, in the order a node meets them:

* draw detection (repetition, fifty-move rule) and mate-distance bounds
* transposition table probe (exact / lower / upper bounds, mate scores
  stored relative to the node)
* check extension
* null-move pruning (R = 2, skipped in check and without non-pawn material)
* principal variation search with late move reductions for quiet moves
* move ordering: TT move, MVV-LVA captures, promotions, two killers, history
* quiescence search over captures and queen promotions with stand-pat and
  delta pruning

The search is deterministic for a given position, depth and history, which
makes node counts usable as a regression signal (see ``chessaipro bench``).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from chessaipro.board import (
    BLACK,
    FLAG_EN_PASSANT,
    KING,
    PAWN,
    QUEEN,
    VALID_SQUARES,
    Board,
    move_flags,
    move_from,
    move_promotion,
    move_to,
    move_to_uci,
)
from chessaipro.evaluate import PIECE_VALUES, evaluate

MATE_SCORE = 100_000
MATE_THRESHOLD = MATE_SCORE - 1_000
INFINITY = 1_000_000
MAX_PLY = 128

EXACT, LOWER, UPPER = 0, 1, 2

_MVV_LVA_VICTIM = {PAWN: 1, 2: 3, 3: 3, 4: 5, QUEEN: 9, KING: 0}


@dataclass(slots=True)
class Limits:
    """Search limits; any combination may be set. ``None`` means unlimited."""

    depth: int | None = None
    movetime_ms: int | None = None
    nodes: int | None = None
    soft_time_ms: int | None = None


@dataclass(slots=True)
class SearchInfo:
    """Progress report emitted after each completed iteration."""

    depth: int
    score: int
    nodes: int
    time_ms: int
    pv: list[int] = field(default_factory=list)

    @property
    def mate_in(self) -> int | None:
        """Moves to mate (negative if being mated), or None for a centipawn score."""
        if abs(self.score) < MATE_THRESHOLD:
            return None
        plies = MATE_SCORE - abs(self.score)
        moves = (plies + 1) // 2
        return moves if self.score > 0 else -moves


@dataclass(slots=True)
class SearchResult:
    best_move: int | None
    score: int
    depth: int
    nodes: int
    pv: list[int]
    time_ms: int


class _Stop(Exception):
    """Raised inside the tree when a limit is hit; caught at the root."""


class Searcher:
    """Reusable searcher; keeps its transposition table between searches."""

    def __init__(self, table_size: int = 1 << 20) -> None:
        self.table_size = table_size
        self.table: dict[int, tuple[int, int, int, int]] = {}
        self.stop_event = threading.Event()
        self.nodes = 0
        self._deadline = 0.0
        self._node_limit: int | None = None
        self._killers: list[list[int]] = []
        self._history: dict[int, int] = {}

    def clear(self) -> None:
        """Forget everything learned (call on a new game)."""
        self.table.clear()
        self._history.clear()

    # ---------------------------------------------------------------- root

    def search(
        self,
        board: Board,
        limits: Limits | None = None,
        on_iteration: Callable[[SearchInfo], None] | None = None,
    ) -> SearchResult:
        """Search ``board`` within ``limits`` and return the best move found."""
        limits = limits or Limits(depth=4)
        # Work on a copy: a limit can interrupt the tree between make and
        # unmake, and the caller's board must come back untouched.
        board = board.copy()
        self.stop_event.clear()
        self.nodes = 0
        self._node_limit = limits.nodes
        self._killers = [[0, 0] for _ in range(MAX_PLY + 1)]
        self._history = {}
        start = time.perf_counter()
        self._deadline = start + limits.movetime_ms / 1000.0 if limits.movetime_ms else float("inf")
        soft_deadline = start + limits.soft_time_ms / 1000.0 if limits.soft_time_ms else float("inf")
        max_depth = limits.depth or MAX_PLY

        root_moves = board.legal_moves()
        if not root_moves:
            score = -MATE_SCORE if board.in_check() else 0
            return SearchResult(None, score, 0, 0, [], 0)

        best_move = root_moves[0]
        best_score = -INFINITY
        best_pv: list[int] = [best_move]
        completed_depth = 0
        for depth in range(1, max_depth + 1):
            try:
                score, pv = self._root(board, depth, root_moves, best_move)
            except _Stop:
                break
            best_score = score
            if pv:
                best_move = pv[0]
                best_pv = pv
            completed_depth = depth
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            if on_iteration:
                on_iteration(SearchInfo(depth, score, self.nodes, elapsed_ms, list(pv)))
            if abs(score) >= MATE_THRESHOLD and MATE_SCORE - abs(score) <= depth:
                break  # a forced mate was proven within the full-width horizon
            if len(root_moves) == 1 and limits.depth is None:
                break
            if time.perf_counter() >= soft_deadline:
                break
        if completed_depth == 0:
            best_score = evaluate(board)
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return SearchResult(best_move, best_score, completed_depth, self.nodes, best_pv, elapsed_ms)

    def _root(self, board: Board, depth: int, root_moves: list[int], previous_best: int) -> tuple[int, list[int]]:
        alpha, beta = -INFINITY, INFINITY
        best_score = -INFINITY
        best_pv: list[int] = []
        ordered = sorted(root_moves, key=lambda move: self._order_key(board, move, previous_best, 0), reverse=True)
        for index, move in enumerate(ordered):
            board.make_move(move)
            child_pv: list[int] = []
            if index == 0:
                score = -self._negamax(board, depth - 1, -beta, -alpha, 1, child_pv, True)
            else:
                score = -self._negamax(board, depth - 1, -alpha - 1, -alpha, 1, child_pv, True)
                if alpha < score < beta:
                    child_pv = []
                    score = -self._negamax(board, depth - 1, -beta, -alpha, 1, child_pv, True)
            board.unmake_move()
            if score > best_score:
                best_score = score
                best_pv = [move, *child_pv]
            alpha = max(alpha, score)
        self._store(board.zobrist, depth, best_score, EXACT, best_pv[0] if best_pv else 0, 0)
        return best_score, best_pv

    # ---------------------------------------------------------------- tree

    def _check_limits(self) -> None:
        if self.stop_event.is_set():
            raise _Stop
        if self._node_limit is not None and self.nodes >= self._node_limit:
            raise _Stop
        if time.perf_counter() >= self._deadline:
            raise _Stop

    def _negamax(
        self,
        board: Board,
        depth: int,
        alpha: int,
        beta: int,
        ply: int,
        pv: list[int],
        allow_null: bool,
    ) -> int:
        self.nodes += 1
        if self.nodes & 1023 == 0:
            self._check_limits()

        if board.halfmove_clock >= 100 or board.is_repetition(2):
            return 0
        if ply >= MAX_PLY:
            return evaluate(board)

        # Mate-distance pruning.
        alpha = max(alpha, -MATE_SCORE + ply)
        beta = min(beta, MATE_SCORE - ply - 1)
        if alpha >= beta:
            return alpha

        in_check = board.in_check()
        if in_check:
            depth += 1
        if depth <= 0:
            return self._quiescence(board, alpha, beta, ply)

        is_pv_node = beta - alpha > 1
        entry = self.table.get(board.zobrist)
        table_move = 0
        if entry is not None:
            entry_depth, entry_score, entry_flag, table_move = entry
            if entry_depth >= depth and not is_pv_node:
                score = _score_from_table(entry_score, ply)
                if entry_flag == EXACT:
                    return score
                if entry_flag == LOWER and score >= beta:
                    return score
                if entry_flag == UPPER and score <= alpha:
                    return score

        if allow_null and not in_check and not is_pv_node and depth >= 3 and _has_non_pawn_material(board):
            board.make_null_move()
            score = -self._negamax(board, depth - 3, -beta, -beta + 1, ply + 1, [], False)
            board.unmake_null_move()
            if score >= beta:
                return beta

        moves = board.pseudo_legal_moves()
        moves.sort(key=lambda move: self._order_key(board, move, table_move, ply), reverse=True)

        us = board.side
        them = us ^ BLACK
        original_alpha = alpha
        best_score = -INFINITY
        best_move = 0
        legal = 0
        for move in moves:
            board.make_move(move)
            if board.is_attacked(board.king_square[us], them):
                board.unmake_move()
                continue
            legal += 1
            child_pv: list[int] = []
            quiet = not board_last_was_tactical(board, move)
            gives_check = board.in_check()
            if legal == 1:
                score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1, child_pv, True)
            else:
                reduction = 0
                if depth >= 3 and legal > 4 and quiet and not in_check and not gives_check:
                    reduction = 1 if legal <= 10 else 2
                score = -self._negamax(board, depth - 1 - reduction, -alpha - 1, -alpha, ply + 1, child_pv, True)
                if reduction and score > alpha:
                    child_pv = []
                    score = -self._negamax(board, depth - 1, -alpha - 1, -alpha, ply + 1, child_pv, True)
                if alpha < score < beta:
                    child_pv = []
                    score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1, child_pv, True)
            board.unmake_move()

            if score > best_score:
                best_score = score
                best_move = move
                if score > alpha:
                    alpha = score
                    pv[:] = [move, *child_pv]
                    if score >= beta:
                        if quiet:
                            self._remember_cutoff(move, depth, ply)
                        break

        if legal == 0:
            return -MATE_SCORE + ply if in_check else 0

        if best_score <= original_alpha:
            flag = UPPER
        elif best_score >= beta:
            flag = LOWER
        else:
            flag = EXACT
        self._store(board.zobrist, depth, best_score, flag, best_move, ply)
        return best_score

    def _quiescence(self, board: Board, alpha: int, beta: int, ply: int) -> int:
        self.nodes += 1
        if self.nodes & 1023 == 0:
            self._check_limits()
        stand_pat = evaluate(board)
        if ply >= MAX_PLY:
            return stand_pat
        if stand_pat >= beta:
            return stand_pat
        alpha = max(alpha, stand_pat)

        us = board.side
        them = us ^ BLACK
        moves = board.pseudo_legal_moves(captures_only=True)
        moves.sort(key=lambda move: self._capture_key(board, move), reverse=True)
        best = stand_pat
        for move in moves:
            victim = board.squares[move_to(move)] & 7
            gain = PIECE_VALUES.get(victim, 0) if victim else (100 if move_flags(move) & FLAG_EN_PASSANT else 0)
            if move_promotion(move):
                gain += PIECE_VALUES[QUEEN] - PIECE_VALUES[PAWN]
            if stand_pat + gain + 200 < alpha:
                continue  # delta pruning: even winning this cannot raise alpha
            board.make_move(move)
            if board.is_attacked(board.king_square[us], them):
                board.unmake_move()
                continue
            score = -self._quiescence(board, -beta, -alpha, ply + 1)
            board.unmake_move()
            if score > best:
                best = score
                if score > alpha:
                    alpha = score
                    if score >= beta:
                        break
        return best

    # ------------------------------------------------------------ ordering

    def _capture_key(self, board: Board, move: int) -> int:
        victim = board.squares[move_to(move)] & 7
        attacker = board.squares[move_from(move)] & 7
        victim_value = _MVV_LVA_VICTIM.get(victim, 1) if victim else 1
        key = victim_value * 16 - _MVV_LVA_VICTIM.get(attacker, 1)
        if move_promotion(move) == QUEEN:
            key += 80
        return key

    def _order_key(self, board: Board, move: int, table_move: int, ply: int) -> int:
        if move == table_move:
            return 1 << 30
        if board.squares[move_to(move)] or move_flags(move) & FLAG_EN_PASSANT or move_promotion(move):
            return (1 << 24) + self._capture_key(board, move)
        killers = self._killers[ply] if ply < len(self._killers) else (0, 0)
        if move == killers[0]:
            return 1 << 22
        if move == killers[1]:
            return (1 << 22) - 1
        return self._history.get(move & 0x3FFF, 0)

    def _remember_cutoff(self, move: int, depth: int, ply: int) -> None:
        killers = self._killers[ply]
        if killers[0] != move:
            killers[1] = killers[0]
            killers[0] = move
        key = move & 0x3FFF
        self._history[key] = min(self._history.get(key, 0) + depth * depth, 1 << 20)

    # ---------------------------------------------------------- tt helpers

    def _store(self, key: int, depth: int, score: int, flag: int, move: int, ply: int) -> None:
        if len(self.table) >= self.table_size:
            self.table.clear()
        existing = self.table.get(key)
        if existing is not None and existing[0] > depth and flag != EXACT:
            return
        self.table[key] = (depth, _score_to_table(score, ply), flag, move)

    def principal_variation(self, board: Board, max_length: int = 20) -> list[int]:
        """Follow best moves stored in the transposition table."""
        line = []
        probe = board.copy()
        seen = set()
        for _ in range(max_length):
            entry = self.table.get(probe.zobrist)
            if entry is None or not entry[3] or probe.zobrist in seen:
                break
            seen.add(probe.zobrist)
            move = entry[3]
            if move not in probe.legal_moves():
                break
            line.append(move)
            probe.make_move(move)
        return line


def board_last_was_tactical(board: Board, move: int) -> bool:
    """True if ``move`` (just made on ``board``) captured or promoted."""
    if move_promotion(move) or move_flags(move) & FLAG_EN_PASSANT:
        return True
    return board._undo[-1].captured != 0


def _has_non_pawn_material(board: Board) -> bool:
    side = board.side
    for square in VALID_SQUARES:
        piece = board.squares[square]
        if piece and piece & 8 == side and piece & 7 not in (PAWN, KING):
            return True
    return False


def _score_to_table(score: int, ply: int) -> int:
    if score >= MATE_THRESHOLD:
        return score + ply
    if score <= -MATE_THRESHOLD:
        return score - ply
    return score


def _score_from_table(score: int, ply: int) -> int:
    if score >= MATE_THRESHOLD:
        return score - ply
    if score <= -MATE_THRESHOLD:
        return score + ply
    return score


def format_score(score: int) -> str:
    """UCI score string: ``cp 35`` or ``mate 3`` / ``mate -2``."""
    if abs(score) >= MATE_THRESHOLD:
        plies = MATE_SCORE - abs(score)
        moves = (plies + 1) // 2
        return f"mate {moves if score > 0 else -moves}"
    return f"cp {score}"


def pv_to_uci(pv: list[int]) -> str:
    return " ".join(move_to_uci(move) for move in pv)
