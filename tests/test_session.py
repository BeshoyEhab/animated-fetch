import io

import pytest

from animated_fetch.session import TerminalSession, _frame_buffer


def test_non_interactive_draw_strips_ansi_and_does_not_hide_cursor():
    output = io.StringIO()
    session = TerminalSession(io.StringIO(), output)
    assert not session.interactive
    session.draw(["\x1b[31mhello\x1b[0m"], 1)
    assert output.getvalue() == "hello\n"
    assert "\x1b[?25l" not in output.getvalue()


def test_frame_buffer_builds_cursor_up_and_line_clears():
    assert _frame_buffer(["a", "b"], 2) == "\x1b[2A\ra\x1b[K\nb\x1b[K\n"


def test_non_interactive_wait_key_returns_immediately():
    session = TerminalSession(io.StringIO(), io.StringIO())
    assert session.wait_key(10.0) is True


def test_non_interactive_clear_and_reserve_write_nothing():
    output = io.StringIO()
    session = TerminalSession(io.StringIO(), output)
    session.reserve(3)
    session.clear(3)
    assert output.getvalue() == ""


def test_session_restores_terminal_on_sigterm():
    import os
    import pty
    import signal
    import termios

    master, slave = pty.openpty()
    try:
        old = termios.tcgetattr(slave)
        inp = os.fdopen(os.dup(slave), "r", buffering=1)
        out = os.fdopen(os.dup(slave), "w", buffering=1)
        try:
            session = TerminalSession(inp, out)
            with pytest.raises(SystemExit):
                with session:
                    assert termios.tcgetattr(slave) != old
                    handler = signal.getsignal(signal.SIGTERM)
                    assert callable(handler)
                    handler(signal.SIGTERM, None)
            assert termios.tcgetattr(slave) == old
            assert signal.getsignal(signal.SIGTERM) is not handler
        finally:
            inp.close()
            out.close()
    finally:
        os.close(master)
        os.close(slave)
