"""The fork server, end to end, offline (CKM-dqgcdk).

Each test runs the shim the way Claude Code runs a stdio server: a child
process with pipes, talking MCP. Nothing reaches Graph: the tests list
tools only. State and profiles live in tmp, so a test daemon never meets
a real one.
"""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("mcp")

PROFILES = '[profiles.p]\ntenant_id = "t1"\nclient_id = "c1"\n'


@pytest.fixture
def env(tmp_path):
    profiles = tmp_path / "profiles.toml"
    profiles.write_text(PROFILES)
    environment = dict(os.environ, XDG_STATE_HOME=str(tmp_path / "state"),
                       CKM365_PROFILES=str(profiles))
    yield environment
    # stop any daemon this test started
    for sock in (tmp_path / "state" / "ckm365").glob("fork-*.sock"):
        out = subprocess.run(["pgrep", "-f", f"ckm365.forkserver {sock}"],
                             capture_output=True, text=True).stdout.split()
        for pid in out:
            os.kill(int(pid), signal.SIGKILL)


def _shim(env, *args):
    return subprocess.Popen(
        [sys.executable, "-m", "ckm365.shim", "serve", "--preset", "mail", *args],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, text=True)


def _rpc(proc, msg_id, method, params=None):
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": msg_id, "method": method,
                                 "params": params or {}}) + "\n")
    proc.stdin.flush()
    while True:
        line = proc.stdout.readline()
        assert line, proc.stderr.read()
        reply = json.loads(line)
        if reply.get("id") == msg_id:
            return reply


def _handshake(proc):
    init = _rpc(proc, 1, "initialize", {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"}})
    proc.stdin.write(json.dumps({"jsonrpc": "2.0",
                                 "method": "notifications/initialized"}) + "\n")
    proc.stdin.flush()
    return init


def _tree(state):
    """(daemon pid, forked server pids) for the daemon under this state dir.

    Forked servers share the daemon's command line; the daemon is the one
    whose parent is not among them."""
    for _ in range(50):
        socks = list((state / "ckm365").glob("fork-*.sock"))
        if socks:
            matching = subprocess.run(
                ["pgrep", "-f", f"ckm365.forkserver {socks[0]}"],
                capture_output=True, text=True).stdout.split()
            parents = {int(pid): int(Path(f"/proc/{pid}/stat").read_text().split()[3])
                       for pid in matching if Path(f"/proc/{pid}").exists()}
            roots = [pid for pid, ppid in parents.items() if ppid not in parents]
            kids = [pid for pid, ppid in parents.items() if ppid in roots]
            if roots and kids:
                return roots[0], kids
        time.sleep(0.1)
    raise AssertionError("no forked server found")


def _gone(pid, within=10.0):
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
            with open(f"/proc/{pid}/stat") as f:
                if f.read().split()[2] == "Z":
                    return True
        except (ProcessLookupError, FileNotFoundError):
            return True
        time.sleep(0.1)
    return False


def test_a_session_gets_a_working_server_through_the_daemon(env, tmp_path):
    proc = _shim(env)
    try:
        assert _handshake(proc)["result"]["serverInfo"]["name"] == "ckm365"
        tools = _rpc(proc, 2, "tools/list")["result"]["tools"]
        assert "list_messages" in {t["name"] for t in tools}
        assert "send_draft" not in {t["name"] for t in tools}  # read tier
        daemon, kids = _tree(tmp_path / "state")
        assert proc.pid not in kids and len(kids) == 1
    finally:
        proc.stdin.close()
    assert proc.wait(timeout=10) == 0
    assert all(_gone(k) for k in kids)


def test_sessions_keep_their_own_tier(env):
    reader, writer = _shim(env), _shim(env, "--write")
    try:
        _handshake(reader), _handshake(writer)
        read_tools = {t["name"] for t in _rpc(reader, 2, "tools/list")["result"]["tools"]}
        write_tools = {t["name"] for t in _rpc(writer, 2, "tools/list")["result"]["tools"]}
        assert "create_draft" in write_tools and "create_draft" not in read_tools
    finally:
        reader.stdin.close(), writer.stdin.close()
        reader.wait(timeout=10), writer.wait(timeout=10)


def test_killing_the_shim_stops_its_server(env, tmp_path):
    proc = _shim(env)
    _handshake(proc)
    _, kids = _tree(tmp_path / "state")
    proc.kill()
    proc.wait(timeout=5)
    assert all(_gone(k) for k in kids)


def test_one_daemon_serves_concurrent_starts(env, tmp_path):
    procs = [_shim(env) for _ in range(4)]
    try:
        for proc in procs:
            _handshake(proc)
        socks = list((tmp_path / "state" / "ckm365").glob("fork-*.sock"))
        assert len(socks) == 1
        matching = subprocess.run(["pgrep", "-f", f"ckm365.forkserver {socks[0]}"],
                                  capture_output=True, text=True).stdout.split()
        # forked servers share the daemon's command line: count the roots
        parents = {pid: Path(f"/proc/{pid}/stat").read_text().split()[3]
                   for pid in matching}
        daemons = [pid for pid, ppid in parents.items() if ppid not in parents]
        assert len(daemons) == 1 and len(matching) == 1 + len(procs)
    finally:
        for proc in procs:
            proc.stdin.close()
            proc.wait(timeout=10)


def test_the_session_environment_wins_over_the_daemons(env, tmp_path):
    """The daemon was started by the first session; a later one with a
    different environment must not inherit the first one's."""
    first = _shim(env)
    _handshake(first)
    other = tmp_path / "other.toml"
    other.write_text('[profiles.q]\ntenant_id = "t2"\nclient_id = "c2"\n')
    second = _shim(dict(env, CKM365_PROFILES=str(other)))
    try:
        _handshake(second)
        # no Graph call: check_recipients only resolves the profile
        ok = _rpc(second, 2, "tools/call", {"name": "check_recipients",
                  "arguments": {"addresses": ["a@b.example"], "account": "q"}})
        assert not ok["result"].get("isError"), ok
        leaked = _rpc(second, 3, "tools/call", {"name": "check_recipients",
                      "arguments": {"addresses": ["a@b.example"], "account": "p"}})
        assert leaked["result"].get("isError")
    finally:
        first.stdin.close(), second.stdin.close()
        first.wait(timeout=10), second.wait(timeout=10)


def test_any_failure_before_the_handoff_serves_in_process(monkeypatch):
    from ckm365 import shim
    served = []

    def broken(argv):
        raise TimeoutError("fork server did not come up")
    monkeypatch.setattr(shim, "hand_off", broken)
    monkeypatch.setattr(shim, "_serve_here", served.append)
    monkeypatch.setattr(sys, "argv", ["shim", "serve", "--preset", "mail"])
    shim.main()
    assert served == [["serve", "--preset", "mail"]]
