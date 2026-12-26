"""The local server behind --draw."""

import http.client
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from animated_fetch import completions, drawing
from animated_fetch.cli import main
from animated_fetch.drawing import Drawing

ROOT = Path(__file__).resolve().parents[1]


def make(color=(255, 0, 0)):
    return Drawing(24, 24, 8, (color,), (bytes([1]) + bytes(575),))


RED, BLUE = drawing.dump(make()), drawing.dump(make((0, 0, 255)))


class Client:
    def __init__(self, server):
        self.server = server
        url = urlsplit(server.url)
        self.port, self.token = url.port, parse_qs(url.query)["t"][0]

    def __call__(self, method, path, body=None, **headers):
        """Send a request; a header given as None is left out."""
        send = {"X-Draw-Token": self.token, **{k.replace("_", "-"): v for k, v in headers.items()}}
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body, {k: v for k, v in send.items() if v is not None})
            answer = conn.getresponse()
            return answer.status, answer.read(), answer.headers
        finally:
            conn.close()

    def start(self):
        status, body, _ = self("GET", "/api/start")
        assert status == 200
        return json.loads(body)


@pytest.fixture
def open_page(user_dir):
    from animated_fetch.draw.server import make_server
    servers = []

    def start(name="my-cat"):
        server = make_server(name, preview_rows=23)
        servers.append(server)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        return Client(server)

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_save_and_reopen(open_page, user_dir):
    page = open_page()
    first = page.start()
    assert (first["name"], first["rows"], first["drawing"], first["revision"]) == ("my-cat", 23, None, "none")
    status, body, _ = page("PUT", "/api/drawing", RED, X_Revision="none")
    assert status == 200
    again = open_page().start()
    assert again["revision"] == json.loads(body)["revision"] != "none"
    assert again["drawing"] == json.loads(RED)
    assert drawing.load(user_dir / "my-cat.drawing.json") == make()


@pytest.mark.parametrize("token", [None, "wrong", "é"])
@pytest.mark.parametrize(("method", "path"), [("GET", "/api/start"), ("PUT", "/api/drawing"), ("POST", "/api/gif")])
def test_refuses_a_missing_or_wrong_token(open_page, user_dir, method, path, token):
    body = None if method == "GET" else RED
    assert open_page()(method, path, body, X_Draw_Token=token, X_Revision="none")[0] == 403
    assert list(user_dir.iterdir()) == []


def test_refuses_other_host_names(open_page):
    page = open_page()
    for path in ("/", "/api/start"):
        assert page("GET", path, Host="evil.example")[0] == 403
        assert page("GET", path, Host=f"evil.example:{page.port}")[0] == 403
        assert page("GET", path, Host="localhost:9000")[0] == 200        # a forwarded port
    assert page.server.server_address[0] == "127.0.0.1"


def test_two_tabs(open_page, user_dir):
    page = open_page()
    assert page("PUT", "/api/drawing", RED, X_Revision="none")[0] == 200
    status, body, _ = page("PUT", "/api/drawing", BLUE, X_Revision="none")
    assert status == 409
    assert drawing.load(user_dir / "my-cat.drawing.json") == make()
    latest = json.loads(body)["revision"]                                # "Use mine"
    assert page("PUT", "/api/drawing", BLUE, X_Revision=latest)[0] == 200
    assert drawing.load(user_dir / "my-cat.drawing.json") == make((0, 0, 255))


def test_bad_saves(open_page, user_dir):
    page = open_page()
    page("PUT", "/api/drawing", RED, X_Revision="none")
    revision = page.start()["revision"]
    status, body, _ = page("PUT", "/api/drawing", b"{}", X_Revision=revision)
    assert status == 400 and json.loads(body)["error"] == "not a drawing file"
    for length, expected in ((str(drawing.MAX_BYTES + 1), 413), ("x", 400), ("-1", 400)):
        assert page("PUT", "/api/drawing", b"", X_Revision=revision, Content_Length=length)[0] == expected
    assert drawing.load(user_dir / "my-cat.drawing.json") == make()


def test_failed_write_is_reported(open_page, monkeypatch):
    page = open_page()

    def full(path, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(drawing, "save", full)
    status, body, _ = page("PUT", "/api/drawing", RED, X_Revision="none")
    assert status == 500 and "No space left on device" in json.loads(body)["error"]


def test_page_files_and_headers(open_page):
    page = open_page()
    status, body, headers = page("GET", "/", X_Draw_Token=None)
    assert status == 200 and b"<!doctype html>" in body.lower()
    assert page.token.encode() not in body
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-store"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Content-Security-Policy"] == \
        "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'"


@pytest.mark.parametrize("path", ["/../cli.py", "/x", "/web/index.html", "/api/x", "/%2e%2e/cli.py"])
def test_unknown_paths(open_page, path):
    page = open_page()
    assert page("GET", path)[0] == 404
    assert page("PUT", path, b"")[0] == 404
    assert page("POST", path, b"")[0] == 404


def test_gif(open_page):
    status, body, headers = open_page()("POST", "/api/gif", RED)
    assert status == 200 and body.startswith(b"GIF89a") and headers["Content-Type"] == "image/gif"
    assert open_page()("POST", "/api/gif", b"{}")[0] == 400


def test_examples_are_valid(open_page):
    examples = open_page().start()["examples"]
    assert sorted(examples) == ["blinking-cat", "bouncing-ball", "campfire"]
    for doc in examples.values():
        d = drawing.parse(json.dumps(doc).encode())
        assert d.width == 48 and 4 <= len(d.frames) <= 12


@pytest.mark.parametrize(("env", "platform", "expected"), [
    ({"DISPLAY": ":0", "SSH_CONNECTION": "x"}, "linux", False),
    ({}, "linux", False),
    ({"DISPLAY": ":0"}, "linux", True),
    ({"WAYLAND_DISPLAY": "wayland-0"}, "linux", True),
    ({}, "darwin", True),
])
def test_should_open_browser(env, platform, expected):
    from animated_fetch.draw.server import should_open_browser
    assert should_open_browser(env, platform) is expected


@pytest.mark.parametrize(("name", "message"), [
    ("Bad Name", "lowercase"), ("mug", "already"), ("mug-classic", "already"), ("broken", "broken.drawing.json")])
def test_draw_refuses_bad_names(user_dir, capsys, name, message):
    (user_dir / "broken.drawing.json").write_text("{}")
    assert main(["--draw", name]) == 2
    out, err = capsys.readouterr()
    assert message in err and "Traceback" not in err and "http" not in out


def test_draw_command_from_start_to_ctrl_c(user_dir):
    env = {**os.environ, "PYTHONPATH": str(ROOT), "SSH_CONNECTION": "x"}
    proc = subprocess.Popen([sys.executable, "-m", "animated_fetch", "--draw", "my-cat"], env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            # background jobs, such as tests run with &, inherit an ignored Ctrl+C
                            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    try:
        assert proc.stdout is not None
        lines = [proc.stdout.readline() for _ in range(3)]
        url = next(word for word in " ".join(lines).split() if word.startswith("http://127.0.0.1:"))
        assert "Press Ctrl+C when you are done" in "".join(lines)
        conn = http.client.HTTPConnection("127.0.0.1", urlsplit(url).port, timeout=5)
        conn.request("GET", "/")
        assert conn.getresponse().status == 200
        conn.close()
        proc.send_signal(signal.SIGINT)
        _, err = proc.communicate(timeout=5)
        assert proc.returncode == 0 and err == ""
    finally:
        proc.kill()
        proc.wait()


def test_completions_and_man_know_draw(capsys):
    for shell in ("bash", "zsh", "fish"):
        assert "-draw" in completions.completion_script(shell) or "-l draw" in completions.completion_script(shell)
    assert main(["--man"]) == 0
    assert r"\-\-draw" in capsys.readouterr().out


def test_page_icon(open_page):
    status, body, headers = open_page()("GET", "/favicon.ico", X_Draw_Token=None)
    assert status == 200 and body.startswith(b"GIF89a") and headers["Content-Type"] == "image/gif"


def test_browser_that_stays_in_the_foreground(user_dir, tmp_path):
    """BROWSER=brave and similar make Python wait for the browser, which waits for the page."""
    log, script = tmp_path / "log", tmp_path / "browser"
    script.write_text(f"""#!{sys.executable}
import os, sys, time, urllib.request
status = urllib.request.urlopen(sys.argv[1], timeout=4).status
with open({str(log)!r} + ".new", "w") as f:
    f.write(f"{{status}} {{os.getpid()}}")
os.rename({str(log)!r} + ".new", {str(log)!r})
time.sleep(20)
""")
    script.chmod(0o755)
    env = {**os.environ, "PYTHONPATH": str(ROOT), "BROWSER": str(script), "DISPLAY": ":0",
           "PATH": str(tmp_path)}       # no desktop tools: they search every app for an unknown browser
    env.pop("SSH_CONNECTION", None)
    proc = subprocess.Popen([sys.executable, "-m", "animated_fetch", "--draw", "my-cat"], env=env,
                            stdout=subprocess.DEVNULL, start_new_session=True)
    browser = None
    try:
        deadline = time.monotonic() + 8
        while not log.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert log.exists(), "the page did not answer the browser"
        status, browser = map(int, log.read_text().split())
        assert status == 200
        assert os.getsid(browser) != proc.pid       # so Ctrl+C in the terminal does not close it
    finally:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        if browser:
            os.kill(browser, signal.SIGKILL)
