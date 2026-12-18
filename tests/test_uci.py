import io
import threading
import time

from chessaipro.board import Board, move_to_uci
from chessaipro.cli import main
from chessaipro.uci import UciEngine, run, time_budget


def run_session(lines: list[str]) -> list[str]:
    output = io.StringIO()
    run(io.StringIO("\n".join(lines) + "\n"), output)
    return output.getvalue().splitlines()


def bestmove(lines: list[str]) -> str:
    moves = [line.split()[1] for line in lines if line.startswith("bestmove")]
    assert len(moves) == 1, lines
    return moves[0]


def test_handshake() -> None:
    lines = run_session(["uci", "isready", "quit"])
    assert lines[0].startswith("id name ChessAIPro")
    assert "uciok" in lines
    assert lines[-1] == "readyok"


def test_go_depth_from_startpos_with_moves() -> None:
    lines = run_session(["position startpos moves e2e4 e7e5 g1f3", "go depth 2"])
    board = Board()
    for text in ("e2e4", "e7e5", "g1f3"):
        board.push_uci(text)
    assert bestmove(lines) in {move_to_uci(move) for move in board.legal_moves()}
    assert any(line.startswith("info depth 2 ") for line in lines)


def test_go_from_fen_finds_mate() -> None:
    lines = run_session(["position fen 6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", "go depth 3"])
    assert bestmove(lines) == "d1d8"
    assert any("score mate 1" in line for line in lines)


def test_go_with_clock_returns_quickly() -> None:
    start = time.perf_counter()
    lines = run_session(["position startpos", "go wtime 3000 btime 3000 winc 0 binc 0"])
    assert time.perf_counter() - start < 3.0
    assert len(bestmove(lines)) in (4, 5)


def test_stop_ends_an_infinite_search() -> None:
    output = io.StringIO()
    engine = UciEngine(output)
    engine.handle("position startpos")
    engine.handle("go infinite")
    time.sleep(0.3)
    stopper = threading.Thread(target=engine.handle, args=("stop",))
    stopper.start()
    stopper.join(timeout=5)
    assert not stopper.is_alive()
    assert len(bestmove(output.getvalue().splitlines())) in (4, 5)


def test_illegal_position_moves_are_reported_and_ignored() -> None:
    lines = run_session(["position startpos moves e2e5", "d"])
    assert any(line.startswith("info string illegal move") for line in lines)
    assert any("Fen: rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1" in line for line in lines)


def test_no_legal_move_reports_null_move() -> None:
    lines = run_session(["position fen 7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "go depth 2"])
    assert bestmove(lines) == "0000"


def test_hash_option_and_unknown_command() -> None:
    output = io.StringIO()
    engine = UciEngine(output)
    engine.handle("setoption name Hash value 8")
    assert engine.searcher.table_size == 8 * 4_000
    engine.handle("frobnicate")
    assert "unknown command" in output.getvalue()


def test_time_budget_stays_inside_the_clock() -> None:
    for remaining in (100, 1_000, 60_000, 600_000):
        soft, hard = time_budget(remaining, 1_000)
        assert 0 < soft <= hard < remaining
    soft, hard = time_budget(60_000, 0, moves_to_go=1)
    assert hard <= 30_000


def test_cli_perft_and_analyse(capsys) -> None:  # type: ignore[no-untyped-def]
    assert main(["perft", "2"]) == 0
    assert "perft 2: 400 nodes" in capsys.readouterr().out
    assert main(["analyse", "--fen", "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1", "--depth", "2"]) == 0
    assert "bestmove Rd8#" in capsys.readouterr().out
    assert main(["perft", "1", "--divide"]) == 0
    assert "e2e4: 1" in capsys.readouterr().out
