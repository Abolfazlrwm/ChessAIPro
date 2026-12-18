"""Universal Chess Interface (UCI) front end.

Supported commands: ``uci``, ``isready``, ``ucinewgame``, ``setoption name
Hash``, ``position [startpos | fen <fen>] [moves ...]``, ``go`` with
``depth``, ``nodes``, ``movetime``, ``wtime``/``btime``/``winc``/``binc``/
``movestogo`` and ``infinite``, ``stop``, ``quit``, plus the non-standard
``d`` (print the board) and ``eval``.

The search runs on a worker thread so ``stop`` and ``quit`` are handled while
the engine thinks, as GUIs expect.
"""

from __future__ import annotations

import sys
import threading
from typing import TextIO

from chessaipro import __version__
from chessaipro.board import START_FEN, Board, IllegalMoveError, move_to_uci
from chessaipro.evaluate import evaluate
from chessaipro.search import Limits, Searcher, SearchInfo, format_score, pv_to_uci

ENGINE_NAME = f"ChessAIPro {__version__}"
ENGINE_AUTHOR = "Abolfazl Ranjbaran"
MOVE_OVERHEAD_MS = 50
# Rough number of transposition-table entries per megabyte in CPython.
ENTRIES_PER_MB = 4_000


def time_budget(remaining_ms: int, increment_ms: int = 0, moves_to_go: int | None = None) -> tuple[int, int]:
    """Return ``(soft_ms, hard_ms)`` for one move under a clock.

    The soft limit decides whether to start another iteration; the hard limit
    aborts the search. Both stay well inside the remaining time.
    """
    usable = max(remaining_ms - MOVE_OVERHEAD_MS, 10)
    horizon = moves_to_go if moves_to_go else 30
    soft = usable // max(horizon, 1) + (increment_ms * 3) // 4
    soft = max(5, min(soft, usable // 4))
    hard = max(10, min(soft * 4, usable // 2))
    return soft, hard


class UciEngine:
    """Line-oriented UCI session reading commands and writing responses."""

    def __init__(self, output: TextIO | None = None) -> None:
        self.output = output or sys.stdout
        self.board = Board()
        self.searcher = Searcher()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def send(self, line: str) -> None:
        with self._lock:
            self.output.write(line + "\n")
            self.output.flush()

    # ------------------------------------------------------------ commands

    def handle(self, line: str) -> bool:
        """Process one command; return False when the session should end."""
        tokens = line.strip().split()
        if not tokens:
            return True
        command, arguments = tokens[0], tokens[1:]
        if command == "uci":
            self.send(f"id name {ENGINE_NAME}")
            self.send(f"id author {ENGINE_AUTHOR}")
            self.send("option name Hash type spin default 64 min 1 max 1024")
            self.send("uciok")
        elif command == "isready":
            self.send("readyok")
        elif command == "ucinewgame":
            self._stop_search()
            self.searcher.clear()
            self.board = Board()
        elif command == "setoption":
            self._set_option(arguments)
        elif command == "position":
            self._stop_search()
            self._set_position(arguments)
        elif command == "go":
            self._stop_search()
            self._go(arguments)
        elif command == "stop":
            self._stop_search()
        elif command == "quit":
            self._stop_search()
            return False
        elif command == "d":
            self.send(self.board.ascii())
            self.send(f"Fen: {self.board.fen()}")
        elif command == "eval":
            self.send(f"static eval: {evaluate(self.board)} cp (side to move)")
        else:
            self.send(f"info string unknown command: {command}")
        return True

    def _set_option(self, arguments: list[str]) -> None:
        if "name" not in arguments or "value" not in arguments:
            return
        name = " ".join(arguments[arguments.index("name") + 1 : arguments.index("value")]).lower()
        value = " ".join(arguments[arguments.index("value") + 1 :])
        if name == "hash":
            try:
                megabytes = max(1, min(1024, int(value)))
            except ValueError:
                return
            self.searcher.table_size = megabytes * ENTRIES_PER_MB
            self.searcher.clear()

    def _set_position(self, arguments: list[str]) -> None:
        if not arguments:
            return
        moves: list[str] = []
        if "moves" in arguments:
            index = arguments.index("moves")
            moves = arguments[index + 1 :]
            arguments = arguments[:index]
        try:
            if arguments[0] == "startpos":
                board = Board(START_FEN)
            elif arguments[0] == "fen":
                board = Board(" ".join(arguments[1:]))
            else:
                self.send(f"info string bad position command: {' '.join(arguments)}")
                return
            for text in moves:
                board.push_uci(text)
        except (ValueError, IllegalMoveError) as error:
            self.send(f"info string {error}")
            return
        self.board = board

    def _go(self, arguments: list[str]) -> None:
        values: dict[str, int] = {}
        infinite = "infinite" in arguments
        for key in ("depth", "nodes", "movetime", "wtime", "btime", "winc", "binc", "movestogo"):
            if key in arguments:
                position = arguments.index(key)
                try:
                    values[key] = int(arguments[position + 1])
                except (IndexError, ValueError):
                    continue

        limits = Limits(depth=values.get("depth"), nodes=values.get("nodes"))
        if "movetime" in values:
            limits.movetime_ms = max(1, values["movetime"] - MOVE_OVERHEAD_MS // 2)
        elif not infinite:
            clock = "wtime" if self.board.side == 0 else "btime"
            increment = "winc" if self.board.side == 0 else "binc"
            if clock in values:
                soft, hard = time_budget(values[clock], values.get(increment, 0), values.get("movestogo"))
                limits.soft_time_ms, limits.movetime_ms = soft, hard
            elif limits.depth is None and limits.nodes is None:
                limits.depth = 5
        board = self.board.copy()

        def worker() -> None:
            result = self.searcher.search(board, limits, self._report)
            if result.best_move is None:
                self.send("bestmove 0000")
                return
            ponder = f" ponder {move_to_uci(result.pv[1])}" if len(result.pv) > 1 else ""
            self.send(f"bestmove {move_to_uci(result.best_move)}{ponder}")

        self._thread = threading.Thread(target=worker, name="chessaipro-search", daemon=True)
        self._thread.start()

    def _report(self, info: SearchInfo) -> None:
        nps = info.nodes * 1000 // max(info.time_ms, 1)
        self.send(
            f"info depth {info.depth} score {format_score(info.score)} nodes {info.nodes} "
            f"nps {nps} time {info.time_ms} pv {pv_to_uci(info.pv)}"
        )

    def _stop_search(self) -> None:
        thread = self._thread
        if thread is not None and thread.is_alive():
            self.searcher.stop_event.set()
            thread.join()
        self._thread = None

    def wait(self) -> None:
        """Block until the current search (if any) has printed its bestmove."""
        thread = self._thread
        if thread is not None:
            thread.join()


def run(input_stream: TextIO | None = None, output: TextIO | None = None) -> None:
    """Run a UCI session until ``quit`` or end of input."""
    engine = UciEngine(output)
    stream = input_stream or sys.stdin
    for line in stream:
        if not engine.handle(line):
            break
    engine.wait()
