"""The fork server behind `python -m ckm365.shim serve` (CKM-dqgcdk).

    python -m ckm365.forkserver <socket path> <lock path>

Started by a shim, never by hand. It imports the MCP SDK and the tools
once, then for every shim that connects it forks a child that runs the
ordinary `serve` on that shim's stdin, stdout and stderr, with that
session's arguments, environment and working directory. The children
share the daemon's memory pages, which is the whole point.

Rules that keep a forked child sound:
- The daemon imports and nothing more: no Ctx, Auth, HTTP client, MSAL
  app, SSL context, thread or event loop exists before a fork, and every
  fork checks that only one thread is running.
- The child replaces its environment completely, closes every fd it was
  not handed, resets signals, and rebuilds sys.std* before `serve` sets
  up logging.
- A child dies with its session: if the shim's connection closes, the
  daemon sends SIGTERM and then SIGKILL; if the daemon dies, the child
  gets SIGTERM (PR_SET_PDEATHSIG).

Only the same user may connect (SO_PEERCRED), on a socket in ckm365's
0700 state directory. The daemon holds its lock file for life, so only
one daemon serves each code fingerprint, and it exits once it has had no
children for IDLE_EXIT seconds.
"""

import array
import ctypes
import fcntl
import gc
import json
import os
import selectors
import signal
import socket
import stat
import struct
import sys
import threading
import time
from pathlib import Path

IDLE_EXIT = 600       # seconds with no children before the daemon exits
HANDOFF_TIMEOUT = 2  # seconds a client gets for each step of the handoff
KILL_GRACE = 5        # seconds between SIGTERM and SIGKILL for an orphaned child
MAX_HEADER = 1 << 20  # the environment rides in the header
PR_SET_PDEATHSIG = 1


def _preload() -> None:
    """Import what every child needs, so the pages are shared. Imports only."""
    import anyio._backends._asyncio  # noqa: F401 - what run() loads first
    import httpx  # noqa: F401
    import mcp.server.stdio  # noqa: F401
    import msal  # noqa: F401
    from mcp.server.mcpserver import MCPServer  # noqa: F401
    from mcp.types import ToolAnnotations  # noqa: F401

    from . import server, tools  # noqa: F401
    gc.collect()
    gc.freeze()  # keep the collector from writing to shared pages


class HandoffError(Exception):
    """A client the daemon turns away: told why, then disconnected."""


def _read_header(conn: socket.socket) -> dict:
    """Step 1: the client's request, one JSON line, no fds yet."""
    data = bytearray()
    while b"\n" not in data:
        chunk = conn.recv(65536)
        if not chunk:
            raise HandoffError("client hung up")
        data += chunk
        if len(data) > MAX_HEADER:
            raise HandoffError("request too large")
    try:
        request = json.loads(data.partition(b"\n")[0])
    except ValueError as exc:
        raise HandoffError("request is not JSON") from exc
    if not (isinstance(request, dict)
            and isinstance(request.get("argv"), list)
            and all(isinstance(a, str) for a in request["argv"])
            and request["argv"][:1] == ["serve"]
            and isinstance(request.get("env"), dict)
            and all(isinstance(k, str) and isinstance(v, str)
                    for k, v in request["env"].items())
            and isinstance(request.get("cwd"), str)):
        raise HandoffError("malformed request")
    return request


def _read_fds(conn: socket.socket) -> list[int]:
    """Step 2, after the daemon said ready: one byte carrying fds 0, 1, 2."""
    fds = array.array("i")
    msg, ancdata, flags, _ = conn.recvmsg(1, socket.CMSG_SPACE(4 * fds.itemsize))
    for level, kind, payload in ancdata:
        if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
            fds.frombytes(payload[:len(payload) - len(payload) % fds.itemsize])
    received = list(fds)
    if len(received) != 3 or not msg or flags & socket.MSG_CTRUNC:
        for fd in received:
            os.close(fd)
        raise HandoffError("expected exactly three fds")
    return received


def _run_child(request: dict, fds: list[int], daemon: int) -> None:
    """In the forked child: become the session's server. Never returns."""
    status = 1
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
        if os.getppid() != daemon:  # it died before prctl took effect
            os._exit(1)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGCHLD):
            signal.signal(sig, signal.SIG_DFL)
        for target, fd in enumerate(fds):
            os.dup2(fd, target)
        for name in os.listdir("/proc/self/fd"):  # listener, other sessions
            if int(name) > 2:
                try:
                    os.close(int(name))
                except OSError:
                    pass
        sys.stdin = open(0, "r", encoding="utf-8", closefd=False)
        sys.stdout = open(1, "w", encoding="utf-8", closefd=False)
        sys.stderr = open(2, "w", encoding="utf-8", closefd=False, buffering=1)
        os.environ.clear()
        os.environ.update(request["env"])
        os.chdir(request["cwd"])
        sys.argv = ["ckm365", *request["argv"]]
        from .server import main
        main(request["argv"])
        status = 0
    except SystemExit as exc:
        status = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    except BaseException:  # noqa: BLE001 - report, never fall back into the daemon
        import traceback
        traceback.print_exc()
    finally:
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:  # noqa: BLE001
            pass
        os._exit(status)


def _send(conn: socket.socket, message: dict) -> None:
    try:
        conn.sendall(json.dumps(message).encode() + b"\n")
    except OSError:
        pass


def _check_dir(path: Path) -> None:
    info = path.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise SystemExit(f"refusing to serve from {path}: not private to this user")


def serve(sock_path: Path, lock_path: Path) -> None:
    _check_dir(sock_path.parent)
    lock = open(lock_path, "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return  # another daemon serves this fingerprint
    _preload()
    sock_path.unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old_umask = os.umask(0o177)
    try:
        listener.bind(str(sock_path))
    finally:
        os.umask(old_umask)
    our_inode = os.stat(sock_path).st_ino
    listener.listen(64)
    listener.setblocking(False)

    selector = selectors.DefaultSelector()
    selector.register(listener, selectors.EVENT_READ)
    children: dict[int, socket.socket | None] = {}  # pid -> its shim's connection
    by_conn: dict[socket.socket, int] = {}
    dying: dict[int, float] = {}               # pid -> when to SIGKILL
    idle_since = time.monotonic()

    def accept() -> None:
        try:
            conn, _ = listener.accept()
        except OSError:  # ECONNABORTED, EAGAIN: nothing to do
            return
        fds: list[int] = []
        try:
            conn.setblocking(True)
            conn.settimeout(HANDOFF_TIMEOUT)
            _, uid, _ = struct.unpack(
                "iII", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                       struct.calcsize("iII")))
            if uid != os.getuid():
                raise HandoffError("peer is another user")
            request = _read_header(conn)
            if threading.active_count() != 1:
                raise HandoffError("fork server has threads; refusing to fork")
            _send(conn, {"ready": True})
            fds = _read_fds(conn)
            daemon = os.getpid()
            child = os.fork()
        except Exception as exc:  # noqa: BLE001 - nothing may kill the daemon
            for fd in fds:
                os.close(fd)
            # Before the fds arrived, the client can safely serve itself.
            _send(conn, {"error": str(exc) or type(exc).__name__})
            conn.close()
            return
        if child == 0:
            _run_child(request, fds, daemon)
        for fd in fds:
            os.close(fd)
        conn.settimeout(None)
        _send(conn, {"pid": child})
        children[child] = conn
        by_conn[conn] = child
        selector.register(conn, selectors.EVENT_READ)

    def tick() -> bool:
        """One pass of the loop; True when the daemon should exit."""
        nonlocal idle_since
        for key, _ in selector.select(timeout=1.0):
            if key.fileobj is listener:
                accept()
                continue
            conn = key.fileobj
            try:
                gone = conn.recv(4096) == b""
            except (OSError, ValueError):
                gone = True
            if gone:  # the shim is gone: its session has ended
                selector.unregister(conn)
                pid = by_conn.pop(conn, None)
                conn.close()
                if pid in children:
                    children[pid] = None
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    dying[pid] = time.monotonic() + KILL_GRACE
        while children:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                break
            if pid == 0:
                break
            conn = children.pop(pid, None)
            dying.pop(pid, None)
            if conn is not None:
                _send(conn, {"exit": os.waitstatus_to_exitcode(status)})
                selector.unregister(conn)
                by_conn.pop(conn, None)
                conn.close()
        now = time.monotonic()
        for pid, when in list(dying.items()):
            if now >= when:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                dying.pop(pid)
        if children:
            idle_since = now
        elif now - idle_since > IDLE_EXIT:
            # unlink only our own socket: a newer daemon may have replaced it
            try:
                if os.stat(sock_path).st_ino == our_inode:
                    sock_path.unlink()
            except OSError:
                pass
            # clients already queued get an answer, so they serve themselves
            while True:
                try:
                    conn, _ = listener.accept()
                except OSError:
                    break
                _send(conn, {"error": "fork server is exiting"})
                conn.close()
            listener.close()
            return True
        return False

    while True:
        try:
            if tick():
                return
        except Exception:  # noqa: BLE001 - a dead daemon takes every session's server with it
            time.sleep(1)


if __name__ == "__main__":
    serve(Path(sys.argv[1]), Path(sys.argv[2]))
