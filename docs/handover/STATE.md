# ckm365: where work stands (6 Dec 2026)

Read this first, then `AGENTS.md`. Older context:
`docs/handover/next-session-ckm365-93.md` (Oct-Nov).

## Two rules that matter most today

1. **This checkout is production.** Every Claude session on this machine
   starts its ckm365 server from `main` in this directory. Whatever is
   checked out here goes live in the next session that starts. So: never
   switch branches here, and merge into `main` only on seanwy's word
   (a release). Develop in the worktree `../ckm365-dev`.
2. **Nothing is pushed or merged without seanwy.** Pushing to GitHub is
   a publish (the repo is public). The three branches below are local
   only and wait on his OK on the CKM slate.

## In flight: three branches, all done, all waiting on seanwy

All three are tested (full suite green on each), Fable-reviewed, and the
review findings are fixed. None is merged or pushed.

| Branch | Card | What |
|---|---|---|
| `fix/vqf0ts-transcript-dates` | vqf0ts | Transcript parts named by each occurrence's own date; old names recognised by transcript id; list cap 100 -> 1000 |
| `fix/nwmdn9-low-findings` | nwmdn9 | The six LOW findings of the 7 Nov security review (calendar exclusions, fence ids, log slug, .part names, check_recipients path, tenant_id) |
| `feat/dqgcdk-forkserver` | dqgcdk | Opt-in fork server: `python -m ckm365.shim serve ...`; `scripts/register-fork-server.sh` converts a registration |

Each branch adds its own `## [Unreleased]` CHANGELOG section, so merging
all three gives three conflicting hunks at the top of CHANGELOG.md: keep
all of them, under one `## [Unreleased]`.

**Next step when seanwy says yes to the release:** in this checkout
(main), merge the three branches, resolve CHANGELOG, run the gate chain
(AGENTS.md), bump to 2.17.0 (VERSION, pyproject.toml, `__init__.py`,
`uv.lock`), tag, push main and the tag (`git push origin main v2.17.0`,
never `--tags`: the local v2.7.0 tag differs from GitHub's). Then move
vqf0ts and nwmdn9 to done.

**Then, on his yes to the switch:** he runs, in this checkout,
`scripts/register-fork-server.sh --dry-run` and then without it (add
`--presets mail,calendar,meetings --root ~/dev/src` if he has also said
yes to those). New sessions use the fork server; running ones are
untouched. Check with `uv run ckm365 doctor --mcp`. Re-measure PSS a day
later with real use (the Fable review asked for this): sum
`/proc/<pid>/smaps_rollup` Pss over the daemon tree and the shims.

## The fork server in one paragraph

A stdlib-only client (`ckm365/shim.py`, about 6 MB PSS) sends the
session's argv, environment and cwd to a daemon (`ckm365/forkserver.py`)
over a Unix socket in the 0700 state dir; on "ready" it passes fds
0/1/2; the daemon forks an ordinary `serve`. One daemon per code
fingerprint (sources, uv.lock, Python), started in its own systemd user
scope so retiring the first session cannot kill it; it exits after ten
idle minutes. Refusal before the fds = the client serves in-process.
Details and measurements: `board/comments/dqgcdk/0vskt1.md`; tests:
`tests/test_forkserver.py` (12, end to end, offline).

## Waiting on seanwy (all on the CKM slate)

Release v2.17.0; switch to the fork server; the folder roots
(`~/dev/src` recommended) and the meetings preset for his registration;
plus the older items (set_categories live test, codex branch cleanup,
humanify, Codex as MCP client, font render check, transcript consent,
audit credentials, the other workstation's unpushed commit and the history
rewrite).

## The CKM slate

Claude Doc "CKM slate" (renamed from "CKM board" on 6 Dec); its link is
in the Registry tab of seanwy's slate. Only the ckm365 Claude session writes
it. P1/P2 changes go to
omni as `CKM changed: ...`; everything open today is P3.
