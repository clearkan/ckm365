# AGENTS.md — start here

You are working on ckm365: a minimal multi-tenant Microsoft Graph MCP server
(mail + calendar) in Python. This file is the entry point for any agent
session; everything else worth knowing is one hop from here.

## Read these, in order, at session start

1. `CLAUDE.md` — the hard rules (deps, tiers, draft-only mail, tenant ops
   are interactive, no secrets/bodies in logs). Non-negotiable.
2. `docs/requirements.md` — the authoritative requirements, generic and
   current. The owner's original brief, which names real tenants, stays
   git-ignored in `tmp/`; you do not need it.
3. `board/` — the task board, in Open Issue Format (https://oif.md) since
   CKM-50. The issue file for whatever you are asked to work on ("let's do
   CKM-18") contains the scope, the design sketch and dependencies — treat
   it as the brief; its history is the comment files under
   `board/comments/<issue-id>/`. Find an issue by its old key with
   `grep -rl 'CKM-18' board/issues` — the keys are kept in `aliases`.
   The DIRECTORY is the status: `git mv` to move it, and never write
   `id`/`status`/`state`/`column` into frontmatter. Validate with
   `uvx --from oifmd oifmd validate board` (ephemeral, not a dependency).
4. `README.md` + `docs/usage-modes.md` — capability tiers and how the two
   real deployments run. `docs/onboarding.md` for the new-user path.
   `docs/graph-direct.md` — the sanctioned way to call Graph directly for
   endpoints with no tool yet (and where Microsoft's API docs live).
5. `CHANGELOG.md` — what shipped when, including hard-won Graph facts.

## The working loop (what "done" means here)

1. Move the board issue to `doing` (`git mv` it — the directory IS the
   status) and add a comment file under `board/comments/<issue-id>/`.
2. Implement in the existing style: sync Python, plain typed tool functions
   (Ctx first arg), dataclass models owning their `$select`, docstrings that
   teach agents (they BECOME the MCP tool descriptions). Core deps are
   frozen at httpx/msal (mcp is an optional extra; models are stdlib
   dataclasses, pydantic-compatible via TypeAdapter but never imported) —
   a new dep needs the owner's explicit sign-off first.
3. Offline tests (`uv run pytest tests/ -q`) — httpx.MockTransport, no
   network, must stay green. Add tests for new behavior incl. gating.
   Then `uv run python scripts/check-identifiers.py` — it must print "no
   identifiers found" before you commit. Also run it over your commit
   MESSAGES (`--rev-range origin/main..HEAD`), which is the half that costs
   a history rewrite when it is wrong. It exists because the public-repo
   rule was breached TWICE in one day by an agent that had just written the
   rule down; a check that runs beats a rule you must remember.
4. Live verification — offline mocks have missed real Graph behavior
   before (see gotchas): run the relevant live check yourself:
   - `uv run ckm365 doctor` — config/login/consent health
   - `uv run python scripts/live-smoke.py <profile>` — read path
     (+ `--shared <mbx>` positive / `--deny <mbx>` negative)
   - `uv run python scripts/draft-cycle-smoke.py <profile>` — write path,
     zero residue
   - `CKM365_LIVE_ACCOUNT=<profile> uv run pytest tests/test_live.py -q`
     — the full integration suite (zero residue, never sends)
   - `CKM365_LIVE_ACCOUNT=<profile> CKM365_LIVE_SEND=1 uv run pytest
     tests/test_live_send_cycle.py -q` — the ONLY test that sends
     (CKM-40): draft+attachment → send → receive → download → reply-all →
     receive, self-addressed only, zero residue. Double-gated on purpose;
     run it when touching the send tier, delivery, or attachments.
   Discover real profile names with `uv run ckm365 doctor` or the
   list_accounts tool — they exist only in `~/.config/ckm365/profiles.toml`,
   never in this repo.
5. Board issue → `done` (`git mv`) with a comment file stating what was
   verified. `uvx --from oifmd oifmd validate board` must report 0 errors.
6. Bump `VERSION` + `pyproject.toml` + `src/ckm365/__init__.py` (SemVer:
   new tools = minor) and add a `CHANGELOG.md` entry.
7. Commit (imperative subject, body says what was verified), tag the
   release (`git tag -a vX.Y.Z -m "..."`), and push commit AND tags to
   `origin main` — downstream consumers (ClearKan) pin to these tags.

## This checkout is production

Every Claude session on the main machine starts its ckm365 server from
`main` in the primary checkout, so whatever is checked out there goes
live in the next session that starts. Never switch branches in it, and
merge into `main` only as a release seanwy has approved. Develop in a
separate worktree (`git worktree add ../ckm365-dev <branch>`). Where work
stands right now: `docs/handover/STATE.md`.

## The CKM slate (seanwy's tracker, since 2026-11-10)

Besides `board/` (the repo's own OIF issues; "board" now means only
that), this project's agent keeps the "CKM slate" (called "CKM board"
until 6 Dec), a Claude Doc that seanwy reads instead of chat; its link is
in the Registry tab of his slate. Format and protocol are omni's
`skills/tracker/SKILL.md`. In short: anything waiting on seanwy goes in
"Your next steps" with the exact next step and a Context (Walk and talk,
At PC, ...); tick items the moment they are done; and whenever a P1 or
P2 row changes, send omni one line, `CKM changed: CKM-xxxxxx <status>,
<Context>, <title>`. Rows reuse the repo board's OIF id where one exists.

## Codex as co-pilot (implementation cards)

Since 2026-10-26 implementation work can be handed to Codex through
omni's `copilot` card loop (`../omni/skills/copilot/SKILL.md`; it is not
linked into the skills directory, read it by path). Claude leads: it
designs, writes the tests, writes the card, reviews the diff and
merges. Codex implements one card in a sandboxed worktree and never
commits; the dispatcher commits and pushes `codex/<id>` on its behalf.
Proven with codex-cli 0.162.x (a ChatGPT subscription login, `codex
login` once per machine). The `omni` checkout owns the dispatcher; ask
there, or read its SKILL.md, before changing how a tick runs. This
section is the only record of the loop that travels with the repo: there
is no agent-private memory to fall back on.

- A card is an issue in `board/issues/todo/` with `copilot-card` in
  `tags` and `codex` in `assignees`. Its body is the whole prompt: name
  the files it may touch with line ranges, the exact gate command and
  the counts expected before and after, and an explicit "not in scope".
  Never `parent:` it to a feature (this board's kinds forbid it); use a
  "Relates to" line. The spec is a test file committed to main that
  `pytest.importorskip`s the module, so main stays green.
- Run the dispatcher by hand (no timer on this box), one tick per call:

      UV_CACHE_DIR=/tmp/uv-copilot-cache XDG_STATE_HOME=/tmp/copilot-xdg-state \
      python3 ../omni/skills/copilot/scripts/copilot.py \
        --board board --repo . --once --no-web [--dry-run]

  `--no-web` always: the sandbox has no network, so Codex cannot reach
  Graph or the profiles even if it tried, and no `CKM365_LIVE_*` test
  ever runs under it. The two variables exist because the sandbox makes
  the home directory READ-ONLY: uv cannot lock its cache there, and the
  state dir is unwritable. Warm the cache once, online, in a throwaway
  worktree (`UV_CACHE_DIR=/tmp/uv-copilot-cache uv sync`, ~43 MB); the
  gate is then `uv run --offline pytest tests/ -q`. `tmp/` is
  git-ignored, so a gate that logs there must `mkdir -p tmp` first.
  `codex sandbox -c 'sandbox_mode="workspace-write"' -- bash -c '...'`
  runs a command under the real sandbox with no model call: prove a gate
  command that way before putting it on a card.
- To ask for changes, add a comment whose body starts `review:`; the
  next tick resumes the same thread (two rounds, then re-brief). Move
  the card to `done` and the next tick removes the worktree.
- THE IDENTIFIER CHECK GATES THE BOARD COMMIT. The dispatcher writes
  Codex's report into a comment file verbatim, and a report that quotes
  an error can carry an absolute path (it did, round 1 of h59xfz).
  Chain `check-identifiers.py && git commit`, never `;`.
- Keep in Claude: anything live (profiles, tokens, send tests,
  signatures), releases (VERSION, CHANGELOG, tags), board moves, the
  merge. Squash-merge the branch, then delete it on origin.
- Codex using ckm365 as an MCP CLIENT is a separate, unstarted question
  (5gkkbh): a global Codex MCP registration would hand live mailboxes to
  these sandboxed dev runs, so it must be scoped before it exists.

## Absolute rules for this PUBLIC repo

- NEVER commit real addresses, tenant names, tenant/client GUIDs, or
  internal project names. Placeholders are `tenant-a.example` /
  `tenant-b.example`, `operator@`, `ops@`, `agent@`, `colleague@`,
  `other-user@`. Real values live in local config and the owner's head.
  This rule has been BREACHED once, so treat it as live rather than
  theoretical: three issues filed from live client work (CKM-43, CKM-47,
  CKM-49) named client organisations, an engagement, an account and a
  document reference. It was caught on 2026-09-15 while the commits were
  still local and scrubbed before any push, but only because someone
  looked. The failure mode is specific and worth naming — an agent writing
  up a live incident copies the details it had in front of it, and the
  identifying ones do not feel like secrets in the moment. When filing from
  a real engagement, write the issue, then re-read it once asking only
  "would a stranger learn who this was about?". Keep every number, error
  code and failure mode; those are the value. Drop the names.
- The same rule covers INFRASTRUCTURE, and it covers COMMIT MESSAGES. A dev
  box's hostname went into a commit message on the public repo on
  2026-09-16, by an agent that had spent the same session enforcing the
  rule — because it read the list above as an enumeration and a hostname
  matched no entry. Server names, box names, internal DNS, IPs and absolute
  paths exposing a machine are all identifiers. Check the commit message,
  not just the diff: a board file is one edit away from clean, a pushed
  commit message needs a history rewrite.
- Never log or print message bodies, subjects of real mail, or tokens —
  ids, counts, and truncated ids only (see `bind()` in tools/context.py
  and the smoke scripts for the pattern).
- Capability tiers are load-bearing security: read by default, `--write`
  gated, `--write --enable-send` gated twice (flag + per-tenant consent +
  per-profile `allow_send`). Anything that causes mail/invites/responses
  to LEAVE the tenant is send-tier (`ctx.require_send(account)`).
- Anything touching a tenant (app registration, consent, RBAC, mailbox
  creation, Exchange grants) is interactive: propose exact commands or use
  the dry-run admin CLI; the owner runs/approves. Scripts under `scripts/`
  follow this (dry-run default, grant-verified consent).

## Map of the code (src/ckm365/, ~1 file per concern)

`config.py` profiles/TOML → `auth.py` MSAL + locked token caches →
`graph.py` httpx client, retry, paging, errors → `models.py` dataclass
projections → `tools/` (context: Ctx/gating/bind/pull; mail; calendar;
watch: delta triggers; accounts; teams: org-scoped discovery, read-only,
separate consent tier) → front doors `server.py` (CLI: serve/
watch/login/logout + admin.py: mailbox/app/doctor) and `agent_tools.py`
(pydantic-ai). Tests: `tests/test_offline.py` + per-module files;
`tests/test_live.py` is the env-gated live suite and
`tests/test_live_send_cycle.py` the doubly-gated one that sends.

`tools/mail/` is the one PACKAGE, split when the single file passed 1000
lines: `common.py` (paths, Prefer headers, draft guard, the compose
fence, /$batch fan-out), `disk.py` (local-disk discipline), `read.py`,
`attachments.py`, `export.py`, `drafts.py`, `verify.py`, `triage.py`. `ckm365.tools.mail` re-exports
every tool, so the SemVer'd import path is unchanged and the split stays
an implementation detail — import from the package, never a submodule.
Shared helpers inside it drop the leading underscore (`message_path`,
`apply_each`); anything still underscored is private to its module.

Ctx/Graph/Auth are safe for concurrent use across threads; call
`Ctx.close()` on shutdown (or use Ctx as a context manager). The flock in
`Auth._lock()` doubles as the in-process serialiser — see its docstring
before touching it.

The SUPPORTED programmatic surface (SemVer'd from v1.4.0, consumed by
ClearKan): `ckm365.tools.Ctx` (create/profile/graph/target/require_*/
close/context-manager), the tool functions in
`ckm365.tools.{mail,calendar,watch,accounts,teams}`, the models they return,
and `Graph(transport=...)` for test injection. Renaming any of these is a
breaking change — `tests/test_offline.py` carries the import contract.

## Gotchas already paid for (do not rediscover)

- Outlook message delta IGNORES `$deltatoken=latest` (directory-only) and
  will enumerate a 92k-message inbox; bootstrap with
  `$filter=receivedDateTime ge <now-60s>` (tools/watch.py).
- `az ad app permission admin-consent` right after a permission update can
  record a stale set and still exit 0 → always verify grants scope-by-scope
  (both consent scripts do).
- Teams meeting provisioning silently no-ops for unlicensed shared-mailbox
  organizers — organize from a licensed account.
- Graph rotates refresh tokens on silent refresh: the cache uses
  reload-before-access + flock; never bypass Auth's helpers.
- `createReply` with a `body` replaces Graph's quoted history — seed first,
  then PATCH the top (`_insert_top`), with If-Match.
- EXCHANGE STRIPS EVERY HTML COMMENT INSIDE `<body>` when it stores a
  message body. Measured 2026-09-15 on both tenants, PATCH then GET: a
  comment and a conditional comment both vanish; an `id`, a `class` and a
  `data-` attribute on a real element all survive verbatim. This is not a
  curiosity — it silently broke the whole compose loop for four weeks
  (CKM-48). Never mark up a body with a comment you intend to read back.
- Our own text in a draft body is FENCED with a pair of empty sentinel
  DIVS (`common.BODY_MARK`/`SIGNATURE_MARK`, CKM-42, marker rebuilt in
  CKM-48) because HTML alone cannot tell our text, the signature and the
  quoted history apart. The 2026-08-18 scripts guessed the boundary from a
  literal phrase inside the signature, which works exactly once.
  `revise_draft` rewrites inside the fence and REFUSES when there is none
  (`insert_if_unfenced=True` opts back in, for an Outlook-written draft);
  `verify_message` reads it back and SAYS (`boundary`) which it used.
- Graph seeds a reply to a PLAIN-TEXT original in a completely different
  shape from an HTML one: no `divRplyFwdMsg`, no `<hr>`, no `<blockquote>`,
  just the quote in `<div class="PlainText">` with `<br>` breaks. Anything
  detecting quoted history has to know both (`verify.py:_QUOTE_MARKS`).
  Test mailboxes differ in which they hold, so this shows up on one tenant
  and not the other — check both before believing a quote-detection change.
- Offline mocks that ECHO a PATCHed body back unchanged cannot see any of
  this, which is how 153 green tests sat on top of a loop that had never
  once worked live. `tests/test_mail_compose.py` now carries one mock that
  models the store instead of echoing it. When a tool's correctness depends
  on what Graph does to what you wrote, the mock has to model that, and the
  live check is not optional — `scripts/draft-cycle-smoke.py` prints
  `boundary=` and would have said `quote` on day one.
- Graph reports `hasAttachments: false` for a message whose only
  attachments are INLINE (a signature image, a pasted screenshot), so
  never skip the attachment listing on the strength of that flag —
  `verify_message` always lists.
- Graph REFUSES standard internet headers on a message PATCH: setting
  `In-Reply-To`/`References` returns 400 `InvalidInternetMessageHeader`
  ("should start with 'x-'"). Only `x-`-prefixed custom headers are
  settable, so threading CANNOT be bolted onto a draft after creation.
- ...but Graph PRESERVES those headers when a message arrives as MIME.
  `POST /users/{mbx}/mailFolders/{folder}/messages` with
  `Content-Type: text/plain` and a base64 RFC-5322 body keeps `From`,
  `Message-ID`, `In-Reply-To` and `References` verbatim. That is the only
  way today to put a correctly-threaded draft, authored by a SHARED
  mailbox, into that shared mailbox's Drafts (CKM-45) — the counterparty's
  message lives in the human's mailbox, so `createReply` has nothing to
  seed from in the persona's.
- A MIME-imported message arrives `isDraft: true` even when POSTed to a
  non-Drafts folder, and `createReply` on it then fails with 400
  `ErrorInvalidReferenceItem`. So importing the counterparty's message to
  reply to it locally does NOT work; compose the reply MIME instead.
- Encode MIME bodies BASE64, never quoted-printable. Python's
  `EmailMessage` defaults to QP, and its soft line breaks (`=\r\n`) come
  back through Exchange mangled — words silently lose a character
  ("set the brief" -> "set =he brief"). It does not show in draft
  listings, only on reading the stored body, so read the body back and
  assert on a few phrases after any MIME import (`cte="base64"`).
- MCP tool schemas come from `bind()`-trimmed signatures; after changing
  tools the running MCP server needs a reconnect (`/mcp`) to show them.
- First Graph hit on a cold mailbox can 503
  (`ErrorInternalServerTransientError`), and a FILTERED list on a large one
  can 503 twice running. The old 3-retry/0.2s-base budget sat inside a
  single blip; since v2.2.0 (CKM-35) 503/504 get 5 retries on a 1s base
  while throttling keeps the old budget. Do not shrink it back.
- Graph `/$batch` takes at most 20 sub-requests, answers them OUT OF ORDER
  (match on the request `id`), needs `Content-Type: application/json` on
  every sub-request carrying a body, and reports per-item failures as
  sub-`status` inside an overall 200 — `Graph.batch()` handles all four.
- `internetMessageHeaders` IS returned on a message COLLECTION GET when
  explicitly `$select`ed (CKM-38 assumed it was not — verified otherwise on
  both tenants, 47-86 headers per row). It is kept off `list_messages`
  anyway on VOLUME grounds: ~10.6-11 KB per row, ~11x a summary row.
  `get_message_headers` fetches it deliberately, 20 messages per `/$batch`,
  and curates before returning. `/$batch` sub-request URLs accept `$select`.
- An attachment upload session answers its LAST chunk with a `Location`
  header in OData FUNCTION form — `.../Attachments('AAMk...=')`, often
  percent-encoded — not the `.../attachments/{id}` shape the rest of the API
  uses. Feeding that last path segment straight back in returns `400
  RequestBroker--ParseUri: unterminated string literal`, which does not
  obviously mean "your id has brackets round it" (attachments.py parses both,
  `tests/test_offline.py` pins all four spellings).
- Graph documents each upload chunk as a multiple of 320 KiB, and CKM-43's
  live workaround used a flat 4 MiB — which is NOT one (4 MiB / 320 KiB =
  12.8) and worked twice anyway. So the rule is not enforced for attachment
  sessions. `add_attachment` uses 12 x 320 KiB = 3.75 MiB regardless, which
  satisfies the documented rule and sits just under the size already proven
  live; do not "simplify" it back to a round 4 MiB.
- Attachment `@odata.type` (`kind` on the model) rides along on a listing
  even when `$select` names five other fields — it is OData control
  information, not a property, so it cannot be selected and cannot be
  suppressed. That is what makes refusing item/referenceAttachment cheap.
- Attachment `size` is NOT the file size: it counts the MIME-encoded
  attachment including headers, measured +210-230 B on synthetic files and
  up to ~3.8 KB on real mail (both tenants). Use it as an upper bound;
  `download_attachment` reports what actually landed.
- `Graph.content()` decodes to `str` (built for VTT transcripts) and will
  corrupt any binary. `Graph.download()` is the streaming byte path — it
  writes to a file and never buffers the body.
- SUBJECT FILTERS, three silent failures, all caught building CKM-40's
  poller against real mailboxes (each returns zero rows — indistinguishable
  from "no such mail"): `subject eq '<exact>'` never matches, even a
  byte-identical subject; `contains(subject,'…')` matches on a small
  mailbox and returns nothing in a 93k-message inbox; and even
  `startswith(subject,'…')` LAGS DELIVERY — a reply delivered at 23:22:09
  stayed invisible to it for the remaining 5 minutes of the poll and was
  found by the same query 11 minutes later. Consequence: never poll for
  just-arrived mail with a subject filter. List newest-first with no
  filter and match client-side, or use the delta tools in watch.py, which
  see it immediately. `list_messages`' docstring carries this.
- A raw `.eml` (`/messages/{id}/$value`) is NOT reliably greppable:
  Exchange base64-encodes body parts. Measured over 10 real messages on
  both tenants, a distinctive word from the message's own preview was
  absent from the raw bytes 3 times; `export_message`'s `.md` record found
  it 10/10, at 4-7x smaller files. Never promise "grep the .eml".
- Teams endpoints REJECT `$top` (400 "Query option 'Top' is not
  allowed"): `/me/joinedTeams`, `/teams/{id}/channels`,
  `/teams/{id}/installedApps` all refuse it — only the `/teams`
  collection accepts it. tools/teams.py sends no `$top` and caps
  client-side via `pull()`; `$select`/`$expand` are fine. Offline mocks
  accept anything, so this only showed up live (it did, on first run).

## Current state (2026-09-16)

Still version 2.6.0 — no code has shipped since. What HAS happened is that
the compose→send→verify loop got used hard on live client engagements, and
the backlog is now mostly defects those runs found. Read the backlog before
planning anything: CKM-43 (add_attachment refuses >3 MB — blocking on two
separate engagements three weeks apart, worked around both times with the
graph-direct upload-session recipe), CKM-48 (revise_draft PREPENDS instead
of replacing on reply drafts, leaving two versions of a client-facing
message in one draft), CKM-47 (reply-draft body renders in the wrong font
unless every paragraph carries the style), CKM-45/CKM-44/CKM-49 (one
cluster: the tooling assumes one mailbox == one identity, and export
records silently lose inline images, threading and Send-As direction),
CKM-46 item 3 (doctor cannot see the MCP registration), CKM-50 (migrate
this board to OIF). CKM-30 is still code-complete in `doing`, blocked on a
tenant switch; CKM-18, CKM-28 and CKM-31 are the older backlog items.

The recurring shape, worth naming: a live gap gets worked around with a
`docs/graph-direct.md` recipe, the recipe works first time, and the gap
stays open. That has now happened three times (CKM-43 twice, CKM-45 once).
Recipes are accruing where tools should be — see Recipe 4, which is the
whole of CKM-45's fix written as a thing every caller must hand-roll.

Version 2.6.0 adds the compose→send→verify loop (CKM-42, the approved
option A of CKM-41): write-tier `revise_draft` (rewrite your text, keep
the quoted history AND the signature — draft bodies are fenced with HTML
comments so the region is exact), `discard_draft`, `remove_attachment`,
per-profile `signature_html` in profiles.toml applied at draft creation,
and read-tier `verify_message` (recipients, attachments, quoted-thread
survival, signature presence, non-ASCII in the text you wrote). No new
Graph scope, no consent, no tenant operation. It was OFFLINE-VERIFIED ONLY
at release; live use since has exercised it heavily and returned two
defects (CKM-47, CKM-48), so treat the loop as live-proven but not
live-clean. Whether `scripts/draft-cycle-smoke.py` was ever run against
this release is unrecorded — run it before relying on the loop.
CKM-41's options B (transcripts/CKM-30) and C (client-tenant
publisher verification/CKM-31) are deliberately NOT started — seanwy
approved A only, by phone, 2026-08-20.

Version 2.5.0. Phases 1-2 done and live-verified on both tenants: 32 tools
(mail/calendar/watch/accounts/teams/meetings), three-tier gating, admin CLI,
multi-user onboarding, event-driven wake pattern. v2.5.0 added read-tier
`export_message` (CKM-39 — a message to disk as a GREPPABLE `.md` record
or raw `.eml`, format chosen by the extension; the record is what makes
correspondence live in a repo without a hand-written sidecar) and the
opt-in live send-cycle test (CKM-40 — the send tier end to end,
self-addressed, zero residue). v2.4.0 added read-tier
`download_attachment` (CKM-32 — attachment bytes stream from Graph's
`$value` straight to disk via the new `Graph.download()`, never through
agent context; confined by `CKM365_DOWNLOAD_ROOT`) and rewrote
`docs/graph-direct.md` as the escape-hatch guide for endpoints with no
tool. v2.3.0 put `to`/`cc` on
every `MessageSummary` (CKM-37 — sent-items correspondents, and which party
a message belongs to in a shared mailbox; measured cost +17% per row, so no
opt-in flag) and added read-tier `get_message_headers` (CKM-38 — a curated,
sanitised, length-capped subset of internet headers with derived
`is_bulk`/`is_auto_reply`; header values stay UNTRUSTED and are for
classification, never authorisation). v2.2.0 added the mail
triage slice (CKM-33/34/35/36): batched `mark_read`/`mark_unread`/`flag`/
`unflag`/`complete_flag`/`move_message` over Graph `/$batch`, first-class
`unread_only`/`flagged_only`/`since`/`from_address` predicates plus
`group_by_sender`, and a longer transient-5xx retry budget. v1.4.0 added the thread-safety
contract and the SemVer'd programmatic API (ClearKan pins these tags);
v1.5.0 the mcp>=2.0 floor fix, Ctx.set_graph, py.typed; v1.6.0 the
app-only mode live-verified (CKM-5: RBAC-only scoping, scripted
Jenkins-ready EXO automation — see docs/app-only-setup.md +
docs/toolchain.md); v1.7.0 made mcp an optional extra (the dev
group still carries mcp so source checkouts serve out of the box); v2.0.0
disconnected pydantic entirely — models are stdlib dataclasses
(pydantic-compatible via TypeAdapter, test-pinned), core deps are exactly
httpx/msal; v2.1.0 added the teams discovery preset (CKM-25 — the option
(c) slice: read-only, org-scoped, SEPARATE consent tier). Teams bot
messaging stays out of this repo by decision (CKM-24). Security +
simplification reviews completed; decisions on deliberately-kept
complexity are recorded in the CKM-14 board history.
