---
type: comment
at: "2026-12-06T00:00:00Z"
by: "claude"
event: "updated"
---

Design for a middle option, measured 6 Dec: a FORK SERVER. It keeps one
process per session, so nothing about tiers, scopes or blocking tools
changes, and it shares memory between those processes.

Why now: about 46 servers on the main host, roughly 60 MB each, nearly
all of it in swap (2.4 GB measured over 40 of them). The host is deep in
swap.

Measured, same host, the real tool registry (mail and calendar, write and
send tiers), tools listed once:

    10 independent servers               529 MB PSS
    10 children forked from one loaded
       parent, parent included           205 MB PSS

So about 60% less. The MCP SDK alone is about 40 MB of a server's 68 MB
peak RSS; a forked child shares it with the parent.

## Shape

- `ckm365 serve --fork-server ...` (or a small shim entry point): a
  STDLIB-ONLY client (about 11 MB). It connects to a Unix socket in the
  state directory (mode 0700), passes its own stdin, stdout and stderr
  over SCM_RIGHTS with its argv, environment and cwd, then waits.
- The daemon has the SDK, ckm365 and the tool modules imported, and
  `gc.freeze()`. Per connection it checks SO_PEERCRED (same uid), forks,
  and the child puts the passed fds on 0/1/2, replaces its environment
  with the session's, chdirs, and runs the ordinary `serve` with the
  session's argv. Each child is exactly today's server, so the tier, the
  token scopes and the blocking `wait_for_message` are untouched.
- The daemon reports the child's pid and later its exit status to the
  shim, which exits with that status. If the shim is killed, the daemon
  kills the child. If the daemon dies, the shim watches the child's pid
  and exits when it does.
- The socket name carries a hash of the installed source (paths, sizes,
  mtimes), so new code gets a new daemon and the old one drains: it exits
  once it has no children and has been idle for ten minutes. No running
  session is ever restarted.
- Any failure before the handoff (no socket, daemon will not start, fd
  passing fails) falls back to an ordinary in-process `serve`, so the
  worst case is today's behaviour.

Not an HTTP listener: the requirements' "stdio only" still holds, and the
socket is reachable only by the same user. Sessions keep their own
privilege, so this does NOT deliver the security win of the read-only
split above; it is the memory win alone, and it does not rule the split
out later.

Turning it on means changing seanwy's MCP registration, so it waits for
his word. Built on branch feat/dqgcdk-forkserver, after a Fable design
review whose changes are in: closing the client's own stdio after the
handoff, SIGTERM then SIGKILL on hangup, PR_SET_PDEATHSIG, a lock held
for the daemon's life, uv.lock and the Python version in the fingerprint,
a one-thread check before every fork, and a full environment swap.

Measured with the real build, the real profiles and the full tool set,
10 sessions, tools listed: 564 MB PSS as plain servers, 324 MB through
the fork server (261 MB daemon and children, 62 MB for the ten clients).
Less than the prototype's 60%: each server still builds its own tool
schemas, profiles and event loop. Against today's `uv run` registration
the saving is larger, since the wrappers (about 9 MB PSS each) go too.
