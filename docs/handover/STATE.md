# ckm365: where work stands (paused 13 Dec 2026)

**Paused 13 Dec.** Sean (13 Dec, via omni): "ask all other agents to stop
at next logical point, commit their state, and make sure all content in
their slates is in state or oif.md or issues. we are pausing claude on
this acccount for a few days." Nothing was mid-task. The CKM slate was
cleared down to one line; everything on it is below or on the board.
The three branches and this state are pushed as branches, never to
main (main needs Sean's word): `fix/vqf0ts-transcript-dates`,
`fix/nwmdn9-low-findings`, `feat/dqgcdk-forkserver`, and
`pause/2026-12-13` (local main: this file plus the 6 Dec handover).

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

## Waiting on seanwy (moved here from the CKM slate, 13 Dec)

Each is the exact question; my recommendation follows. P3 throughout.

1. **Release v2.17.0** with the three branches above? I recommend yes.
   (vqf0ts, nwmdn9, dqgcdk)
2. **After the release, switch to the fork server?** About 46 sessions
   each run their own ckm365; 10 sessions measured 564 MB -> 324 MB
   PSS. Running sessions are untouched. I recommend yes. (dqgcdk)
3. **Folder roots:** where may ckm365 read attachments and write exports?
   Since v2.14.0 only `~/.local/share/ckm365` unless the registration
   says otherwise. I recommend `~/dev/src` for both (hidden folders stay
   refused). (h03k8p)
4. **Add the meetings preset** to his registration (read-only tools; a
   session had to call the code directly on 12 Nov)? I recommend yes, in
   the same re-registration as 3, then one restart. (d0z5f2, no card)
5. **Restart Claude Code / `/mcp` reconnect** so running servers pick up
   v2.14.0+ (forged-fence fix), after 3 and 4. (3s6pwx)
6. **May I live-test set_categories** on his own mailbox (add one test
   category to one message, check, remove)? The only v2.13.0 write not
   tried live. I recommend yes. (zz21hm, no card)
7. **Delete the 7 merged `codex/*` branches on GitHub?** Work is on main;
   deletion cannot be undone. I recommend yes. (k7m2qd, no card)
8. **Update omni's humanify skill:** tell agents to read
   recipient_warnings and never override the exclusion list, and note
   where a send hook would go? I recommend yes. (r4w9ht, no card)
9. **When should Codex sessions get the ckm365 mail tools?** I recommend
   a read-only trial after a release. (5gkkbh)
10. **Font check (At PC):** open a reply draft made with compose_font in
    Outlook desktop and OWA; does the font match the quoted mail? (tc3vj9)
11. **Transcript consent (At PC):** transcript text returns 403 on our
    device-code profiles; it needs tenant admin consent. Which tenant to
    try? (e3b7nr)
12. **Audit credentials (At PC):** approve a read-only app registration
    per tenant for unattended audits (I give exact commands). (2tcqc0)
13. **The other workstation's ckm365 session (At PC):** push or drop its
    unpushed commit 0e76d84, and decide whether to rewrite the public
    history. (b8x3pn, no card)

Later, low priority (cards on the board): client-tenant offering
(vdnws0), mail-to-work-item correlation (nk2jc6), SharePoint file access
(tqxn6f), caption-capture live check (pyr5hy, archived), and two
answered records: cross-tenant calendar sync (0x83nw), Teams persona
options (v6kd7z). Done since 7 Nov: j30wca, 3s6pwx, h03k8p, v0yzaw
(released in v2.14.0).

## The CKM slate

Claude Doc "CKM slate" (renamed from "CKM board" on 6 Dec); its link is
in the Registry tab of seanwy's slate. Only the ckm365 Claude session writes
it. Cleared to one line on 13 Dec for the pause: rebuild it from the list
above when work resumes. P1/P2 changes go to omni as `CKM changed: ...`;
everything open is P3.
