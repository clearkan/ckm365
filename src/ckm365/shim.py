"""A light stand-in for `ckm365 serve` that runs the server in a fork server.

    <venv>/bin/python -m ckm365.shim serve --preset mail,calendar --write ...

Every Claude session starts its own server, about 55 MB each, most of it
the MCP SDK. This client is standard library only (about 11 MB). It hands
its stdin, stdout and stderr to a daemon that has everything imported
once, and the daemon forks a child that runs the ordinary `serve` with
this session's arguments, environment and working directory. Forked
children share the daemon's memory, so a session costs about 20 MB.

Each session still has its own server process, so its tier, token scopes
and blocking tools are exactly as with `ckm365 serve` (CKM-dqgcdk).

- The daemon is keyed by a fingerprint of the installed code (ckm365's
  sources, uv.lock, the Python version): new code starts a new daemon and
  the old one exits once its last session has ended. Running sessions are
  never restarted.
- If anything fails before the handoff, this process runs `serve` itself,
  so the worst case is the old behaviour.
- Run it with the venv's python directly, not `uv run`, or the uv wrapper
  costs another process per session.
"""

import array
import fcntl
import hashlib
import json
import shutil
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from . import __version__

PACKAGE = Path(__file__).resolve().parent
CONNECT_TIMEOUT = 10.0  # a cold daemon imports the SDK first (about 1 s)


def state_dir() -> Path:
    """config.state_dir(), without importing config."""
    base = Path(os.environ.get("XDG_STATE_HOME", "~/.local/state")).expanduser()
    path = base / "ckm365"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def fingerprint() -> str:
    """What the daemon's preloaded code depends on: a change gets a new daemon."""
    digest = hashlib.sha256(f"{__version__}\0{sys.version}\0{sys.executable}".encode())
    for path in sorted(PACKAGE.rglob("*.py")):
        stat = path.stat()
        digest.update(f"{path.relative_to(PACKAGE)}\0{stat.st_size}\0{stat.st_mtime_ns}\0".encode())
    lock = PACKAGE.parent.parent / "uv.lock"  # a source checkout's dependency pins
    if lock.is_file():
        digest.update(lock.read_bytes())
    return digest.hexdigest()[:16]


def paths() -> tuple[Path, Path]:
    key = fingerprint()
    base = state_dir()
    return base / f"fork-{key}.sock", base / f"fork-{key}.lock"


def _connect(sock_path: Path) -> socket.socket | None:
    conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        conn.connect(str(sock_path))
        return conn
    except OSError:
        conn.close()
        return None


def _spawn(sock_path: Path, lock_path: Path) -> subprocess.Popen:
    """Start the daemon in its OWN systemd scope where there is one.

    Each Claude session runs in its own scope (cgroup); a daemon left in
    the first session's would be killed when that session is retired, and
    every other session's server with it. -P and a neutral cwd keep the
    first session's project directory off the daemon's sys.path."""
    command = [sys.executable, "-P", "-m", "ckm365.forkserver",
               str(sock_path), str(lock_path)]
    if shutil.which("systemd-run") and os.environ.get("XDG_RUNTIME_DIR"):
        command = ["systemd-run", "--user", "--scope", "--quiet", "--collect",
                   f"--unit=ckm365-forkserver-{os.getpid()}", *command]
    return subprocess.Popen(command, cwd=sock_path.parent,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True,
                            close_fds=True)


def connect() -> socket.socket:
    """Reach the daemon for this code, starting it if nobody holds its lock."""
    sock_path, lock_path = paths()
    deadline = time.monotonic() + CONNECT_TIMEOUT
    daemon: subprocess.Popen | None = None
    while time.monotonic() < deadline:
        if conn := _connect(sock_path):
            return conn
        if daemon is None:
            with open(lock_path, "a") as lock:
                try:  # free lock: no daemon alive, and no other shim starting one
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass  # a daemon (or a starting one) holds it: just wait
                else:
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    daemon = _spawn(sock_path, lock_path)
        elif daemon.poll() not in (None, 0):
            raise RuntimeError("fork server failed to start")  # don't wait it out
        time.sleep(0.1)
    raise TimeoutError("fork server did not come up")


def _recv_line(conn: socket.socket, buffer: bytearray) -> dict | None:
    while b"\n" not in buffer:
        chunk = conn.recv(4096)
        if not chunk:
            return None
        buffer += chunk
    line, _, rest = bytes(buffer).partition(b"\n")
    buffer[:] = rest
    return json.loads(line)


class Refused(Exception):
    """The daemon turned us away before taking our fds: serve in-process."""


def hand_off(argv: list[str]) -> int:
    """Run serve in the fork server and return its exit status.

    Two steps. The request goes first; only after the daemon answers
    "ready" do our stdin, stdout and stderr follow. Any refusal or hang-up
    before that raises Refused, and serving in-process is then safe,
    because no server can have been forked onto our pipes."""
    conn = connect()
    buffer = bytearray()
    conn.sendall(json.dumps({"argv": argv, "env": dict(os.environ),
                             "cwd": os.getcwd()}).encode() + b"\n")
    ready = _recv_line(conn, buffer)
    if not ready or not ready.get("ready"):
        raise Refused((ready or {}).get("error", "fork server hung up"))
    conn.sendmsg([b"F"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS,
                           array.array("i", (0, 1, 2)).tobytes())])
    started = _recv_line(conn, buffer)
    if started is None:
        # It may already have forked a child onto our pipes: serving here
        # too could put two servers on one session, so give up instead.
        print("ckm365: fork server hung up during the handoff", file=sys.stderr)
        return 1
    if "pid" not in started:  # refused after the fds: it closed its copies
        raise Refused(started.get("error", "fork server refused"))
    # The child has its own copies now. Drop ours, so the session's pipes
    # close when the child exits, and our death cannot hold them open.
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    os.close(null)
    done = _recv_line(conn, buffer)  # blocks until the child exits
    return int(done["exit"]) if done and "exit" in done else 1


def _serve_here(argv: list[str]) -> None:
    from .server import main
    main(argv)


def main() -> None:
    argv = sys.argv[1:]
    if not argv or argv[0] != "serve":
        _serve_here(argv)
        return
    # Default handlers: a SIGTERM from Claude Code ends this process, the
    # socket closes, and the daemon stops the child.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.SIG_DFL)
    try:
        status = hand_off(argv)
    except Exception as exc:  # noqa: BLE001 - any failure: serve as before
        print(f"ckm365: fork server unavailable ({exc}); serving in-process",
              file=sys.stderr)
        _serve_here(argv)
        return
    sys.exit(status)


if __name__ == "__main__":
    main()
