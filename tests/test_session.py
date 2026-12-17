import io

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
