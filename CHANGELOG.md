# Changelog

All notable changes to ckm365 are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/); versions follow SemVer.

## [Unreleased]

### Security
The six low findings from the 7 Nov review (CKM-nwmdn9):
- **Calendar writes honour the exclusion list.** `create_event` with
  attendees, `update_event` on an event with attendees and
  `respond_event` with `send_response` all send mail, but skipped the
  list. An `exclude` match now refuses them. There is no override: to
  invite someone on the list, change the list.
- **`update_draft` refuses ckm365's fence ids in `body_html`,** so a
  flattened body cannot carry a forged fence for `revise_draft`. A pasted
  quote is still allowed there.
- **`export_message` no longer logs the matched record's file name,**
  which holds a subject slug.
- **Atomic writes use a random `.part` name,** so an existing
  `<name>.part` is never overwritten or deleted.
- **`check_recipients(exclusions_file=)` must point inside the
  attachment root,** so it cannot be used to probe other paths.
- **`tenant_id` may hold only letters, digits, dots and dashes** (a GUID
  or a domain), because it is part of the sign-in URL.

## [2.16.0] — 2026-11-26

### Fixed
- **502 is retried, and retries stop at a deadline.** In the 13 Nov
  Exchange Online outage every mailbox call hung 20-30 s and then answered
  502 or 504 `UnknownError`. 502 was not retried at all, and five 504
  retries ran past the MCP client's tool timeout, so agents saw a dead
  tool instead of Graph's error. 502 now retries like 503/504 (idempotent
  methods only), and no retry starts more than 60 s after the first
  attempt, so a call fails with Graph's own error well inside a tool
  timeout.
- **Reply paragraphs no longer run together in Outlook.** The reply Graph
  seeds carries Outlook's stylesheet `P {margin-top:0;margin-bottom:0;}`,
  and our text sits in the same document, so plain `<p>` lost its
  spacing. Every compose tool now gives p, ul, ol, table, blockquote and
  headings in your text an inline `margin:0 0 12pt 0` unless they set a
  margin of their own. The signature and quoted history are untouched.
  Until now this happened only with a profile `compose_font`, and only
  for bare `<p>`.

### Added
- `verify_message` returns `layout_warnings`, which flags a draft whose
  stylesheet zeroes paragraph margins while your text has paragraphs
  without one. The text check alone could not see this.

### Changed
- The disk-root refusal says how to fix it: copy the file under the root,
  or set the root variable on the server's registration.

### Verified
- Offline suite 572 passed, 18 skipped, with 19 new tests. Rendering in
  Outlook desktop and OWA is still to be checked by eye on one reply.

## [2.15.0] — 2026-11-14

### Added
- **`export_meeting_transcripts`** (read, `meetings` preset): every Teams
  meeting in a date range to disk in one call. It reads the calendar,
  takes each online meeting's join URL, and writes transcripts through
  `export_transcript`'s own writer, so file names, records and
  skip-on-rerun are identical. Requested from a live session that
  hand-rolled the calendar-to-transcript loop as scratch scripts.
  - Only transcripts CREATED IN THE RANGE are written. A recurring
    meeting's occurrences share one join URL and one online meeting,
    whose transcript list is the series' whole history, so a plain loop
    over `export_transcript` would download all of it. Part numbers
    still count over the whole list, so a file name never depends on the
    range that fetched it.
  - One outcome per meeting, and one failure never stops the rest:
    `exported`, `no-transcripts`, `not-found`, `other-tenant` (a 403 on a
    meeting whose organiser is in another domain) or `failed`.
  - Shared join URLs, cancelled events and events without one are
    skipped.

### Changed
- The meetings docs and module docstring now say transcripts are readable
  only in the user's own tenant. Being on another tenant's invite is not
  enough: its transcript list answers 403.

### Removed
- teams-transcript skill: pulled for further testing.

### Verified
- Offline suite green, with 8 new tests. Live on a delegated tenant over
  one week: 25 events, 17 meetings, 4 transcripts written, a rerun
  reporting all 4 already there, 10 meetings without a transcript, and
  3 meetings organised in other tenants reported `other-tenant`. The
  correlation was checked directly: 3 of 3 external-organiser meetings
  answered 403, and 14 of 14 same-tenant ones worked. The second
  delegated tenant had no meetings in the range.

## [2.14.0] — 2026-11-10

Security release from the 7 Nov review. **Behaviour change:** disk tools
are now confined even when no root is configured. If you attach files
from, or export into, anywhere other than `~/.local/share/ckm365`, set
`CKM365_ATTACH_ROOT` / `CKM365_DOWNLOAD_ROOT` on your MCP registration.

### Security
- **Disk roots always on** (h03k8p, j30wca). Until now
  `add_attachment` read any file the server could read when
  `CKM365_ATTACH_ROOT` was unset (the default), so an injected agent
  could attach the token cache, `profiles.toml` or `~/.ssh` to a draft;
  and the download, export, transcript and migration tools wrote
  wherever the agent pointed. Both roots now default to
  `~/.local/share/ckm365` (`$XDG_DATA_HOME/ckm365`, created 0700), and
  ckm365's state directory, the profiles file and its directory, and any
  hidden path below the root are refused whatever the root. Symlinks
  are resolved before the check.
- **Exclusion override is the operator's** (v0yzaw). `send_draft(
  override_exclusions=True)` now needs `allow_exclusion_override = true`
  in the profile; without it the send is refused, naming the key. Every
  override that lets an excluded recipient through is logged at WARNING
  (ids and counts only).
- **Forged compose fence** (3s6pwx): a reply's quoted history is written
  by the sender, and a fence planted there could win. An empty-body
  reply or forward wrote no fence of ours, and the fence search took
  the first marker anywhere in the body, so `revise_draft` could write
  our text into the sender's hidden markup while `verify_message`
  reported the boundary as exact. Now every compose path writes the
  body fence (empty when there is no text yet), a body or signature
  fence counts only above the quote Graph seeded (`divRplyFwdMsg`,
  `appendonsend`, `class="PlainText"`), and caller HTML carrying one of
  those markers is refused. A reply whose own text quotes (a
  `<blockquote>`) stays revisable.

### Changed
- `VERSION` was left at 2.12.0 by the 2.13.0 release; it is in step
  again.

## [2.13.0] — 2026-11-07

### Added
- **`set_categories`** (g669gd, CKM-51), write tier beside the other
  triage tools: add and/or remove Outlook categories on a batch of
  messages. Graph's PATCH replaces the whole list, so the tool reads,
  merges (names compare case-insensitively, existing order kept) and
  PATCHes only the messages that change; last write wins if Outlook
  edits the list in between. A name missing from the mailbox's master
  categories is created (colour preset7). That needs
  MailboxSettings.ReadWrite, which ckm365 does not request, so a refusal
  comes back as `master_warning` and the labels still land.
- **`export_transcript`** (kw20z6 gap 2, CKM-44), read tier in the
  `meetings` preset: a Teams meeting's join URL in, EVERY transcript
  part out, in creation order (a stopped and restarted transcription
  makes two, and "newest only" once dropped 32 minutes). Each part is
  written as the verbatim `.vtt` plus an OKF `.md` record of speaker
  turns with `[hh:mm:ss]` and provenance (`transcript_created_utc`,
  `sha256`, `size`), named `<YYYYMMDD_slug_token>-transcript-part<N>`
  like `export_messages`. Reruns skip what exists. Content never passes
  through the agent or the log. Lookup and listing verified live; a
  content pull still needs a tenant with transcript access enabled.
- **`ckm365 doctor --mcp`** (ba1m7k, kw20z6 gap 1): checks the
  Claude Code MCP registration, which is the server's real environment.
  It warns when an app-only profile's credential variables are not
  declared on the registration's `env`, since doctor can pass in a
  terminal while `ckm365 serve` has no credential. It also lists the
  presets the registration does not enable, so a missing `meetings` is
  visible from the tool side. Names only, never values or paths;
  warnings never fail the run.

- **Compose font per paragraph** (tc3vj9), opt-in per profile:
  `compose_font` (e.g. "Calibri,sans-serif") and `compose_size`
  (default 11pt). Outlook does not pass a wrapper's style down to
  paragraphs, so a reply built from bare `<p>` rendered in Times above
  a quoted history in Calibri. With `compose_font` set, each composed
  paragraph that names no font gets Outlook's own styled span and
  12pt bottom margin, in create_reply_draft, create_forward_draft,
  create_draft, revise_draft and create_persona_reply. The signature
  and update_draft are never restyled. Unset, bodies are unchanged.
- **`ckm365 refresh <profile>`** (kw20z6 gap 3): after new consent, a
  still-valid access token minted before it keeps 403ing until it
  expires. `refresh` drops only the cached access tokens, under the
  cache lock, and keeps the refresh token, account and id token, so the
  next call mints a fresh token with the new scopes and no login.
  Contacts no network. Verified live. docs/usage-modes.md now also
  records the Teams transcript kill-switch findings: it can be flipped
  headless, and propagation takes about 45-50 minutes.

### Changed
- **`ckm365 audit` exits by severity** (2tcqc0): 0 clean, 1 WARN,
  2 FAIL, 3 RISK, the highest level winning. `--fail-on
  {warn,fail,risk}` sets the CI threshold (default `risk`, so only RISK
  fails a run as before, but now with code 3 rather than 1). FAIL stays
  distinct: an audit that could not see something is not clean.
  `--baseline FILE` accepts known WARN/RISK findings, which are still
  reported (marked `(baselined)`) but no longer raise the exit code;
  `--write-baseline FILE` writes today's findings (0600; the file names
  real accounts, so keep it out of public repos). FAIL is never
  baselined.

### Fixed
- **Inline images are no longer invisible in exported records**
  (kw20z6 gap 4, CKM-44). Graph says `hasAttachments: false` when every
  attachment is inline, so a message whose substance was two pasted
  images exported as a record with no manifest and bare `[cid:...]`
  markers. The record now lists attachments whenever the text carries
  a cid marker, numbers inline images in the manifest, and rewrites
  each matching marker to `[inline N: name]`; `has_attachments` and the
  `attachments` tag follow the manifest. `Attachment` gains
  `content_id` (selected with the cast
  `microsoft.graph.fileAttachment/contentId`; the plain property is a
  400 live). `export_messages(attachments=True)` now saves inline
  images too, as `<stem>/inline<N>-<name>`, since they routinely share
  a name. Verified live, read-only: 10 of 10 markers on three
  inline-only messages.
- `export_messages(attachments=True)` skips attachments that have no
  bytes (embedded messages, cloud links) instead of failing the whole
  message; the record's manifest still lists them.

## [2.12.0] — 2026-11-07

### Added
- **`search_messages`** (xfccc0), a read-tier tool for searches that can
  match more than 275 messages. Graph's `$search` stops at 275 rows
  SILENTLY (measured on two tenants, root and folder alike). The tool
  adds a KQL `received:` range to the parenthesised query and bisects
  any window that comes back full, until every window is complete; a
  single day that is still full is listed in `truncated_days` instead of
  being cut quietly. Windows run newest first, so `max_results` keeps
  the newest. Live: 385 matches in 3 windows on one tenant, 5,000 (the
  limit) in 55 windows on the other, sorted and unique.
- **`list_mail_folders` reaches subfolders** (xfccc0): `parent` lists one
  folder's children, `recursive` walks the tree. Every `MailFolder` now
  carries `parent_id` and `path` ("Archive/2026/Vendor").

- **Recipient exclusion list** (cw81fa). A profile may name a TOML
  file, `exclusions_file`, of addresses that must not be mailed
  (`action = "exclude"`) or that deserve a second look (`"warn"`), each
  optionally scoped to a subject substring and expiring after `until`.
  Every draft tool (create_draft, create_reply_draft,
  create_forward_draft, update_draft, create_persona_reply) still
  creates the draft with the recipients given and returns
  `recipient_warnings`; reply-all's inherited recipients are checked
  too. `send_draft` REFUSES a draft with an exclude match unless
  `override_exclusions=True`, and its result lists every match. A new
  read tool, `check_recipients`, tests a list first (it alone takes a
  per-call file). A configured list that is missing or invalid is an
  error before any Graph call. TOML rather than the proposed YAML: core
  dependencies stay httpx and msal.

- **`export_messages`**, bulk export (k4r9tw, CKM-53): a thread, a
  folder or a list of ids into a correspondence folder, oldest first,
  named `YYYYMMDD_<slug>_<token>.md` (token: SHA-1 of the Message-ID),
  idempotent through Message-ID dedupe, with optional `.eml`,
  attachments and a dry run. Read tier. Live: one real thread, 4 written,
  a rerun 4 already.

### Changed
- **Exported records know their thread and store each message's new text
  once** (CKM-49, tvtrb0). Measured live first: replies carry
  In-Reply-To and References (up to 23 ids, 1,850 characters), and
  Graph's `uniqueBody` was 14 characters against 54,859 for the full
  chain on one long thread.
  - The body is `uniqueBody` by default, with `body_scope: "unique"`;
    `export_message(full_body=True)`, or an empty uniqueBody, gives the
    full chain and `body_scope: "full"`. The `.eml` is still the whole
    chain.
  - New front-matter keys: `channel: "email"`, `conversation_id`,
    `in_reply_to`, `references`, `web_link`, `body_scope`.
  - `type` is `"Message"` (was `"Email"`), so chat records can share the
    shape; `resource` is the RFC 2392 `mid:` URI of the Message-ID (was
    the per-mailbox webLink, which moves to `web_link`).
  - `Message` gains `conversation_id`, `conversation_index` and
    `unique_body` (the last fetched by export only); `MessageHeaders`
    gains `in_reply_to` and `references`, the latter tokenised by id
    rather than capped at 200 characters.
- **The migration helper brings pre-CKM-49 records up to date** (tvtrb0
  step 2). The planner calls a v0.2 record without `channel`
  `okf-0.2-email` and proposes `upgrade`; the apply step looks the
  message up by Message-ID (the record's own mailbox first, then the
  selected one; a mailbox another tenant owns falls through), reads
  `conversationId` and the internet headers (never a body), and rewrites
  the front matter only: type, channel, `mid:` resource, thread keys,
  `web_link`, `body_scope: "full"` (true of an old body), `generated.by`.
  An OKF v0.1 record gets both upgrades in one write. A record without a
  Message-ID is now `manual` (the upgrade needs Graph). A hand-written
  front matter typed Message is mail when its channel is email or absent.
  Checked on temporary copies of two real folders: 92 records upgraded,
  every body byte-identical, a second run changes nothing.
- `Draft` is now a subclass of `Message` (it was an alias) carrying
  `recipient_warnings`. `isinstance(d, Message)` still holds.
- `list_messages`' description says its `search` stops at 275 silently
  and points to `search_messages`.

### Process
- Codex card h7t3qf for bulk export; at merge: 100 rows per page, no
  second `.eml` for a message already filed under another name, and
  the docstring says how a truncated folder listing is cut.
- Live suite: three new tests (search past the cap, recursive folders,
  check_recipients); 17/17 on both delegated tenants.
- Codex card e8r5wc for the CKM-49 record, merged as delivered; card
  w3c9pg for the upgrade, which stopped on two spec assertions that were
  wrong (an encoded URL); at merge the metadata GET went through
  message_path and a 404 on one candidate mailbox falls through (found
  by the real-folder dry run).
- Codex card v6n4tj for the exclusion list; at merge the error message
  gained its reason and the send log kept its mailbox and message id.
- Codex card z2k7hm; two changes at merge (`hit_max_results` only when
  something was left unsearched; the folder-scope note).

## [2.11.0] — 2026-11-06

### Added
- **`note`, a new planner action** (58x5p7): "not a mail record, nothing
  to migrate", with the reason per file. It covers a record with no front
  matter and no same-stem `.eml`/`.msg`, a hand-written front matter whose
  `type` is not Email, and an `.eml` carrying `X-Unsent` (a draft never
  sent has no Message-ID). Notes take no part in duplicate detection or
  pairing, and `migrate_correspondence` leaves them out of its results.
  Found by a full manual review of a real folder after 2.10.1: its 33
  remaining `manual` items were all correct, and a rerun would have
  reported them again forever.

### Changed
- A `.msg` whose same-stem record carries a Message-ID is now `none`,
  paired to that record. It is still never opened.
- A file with no front matter beside a same-stem mail file stays
  `manual`, and its reason now names the mail file that owns the stem.
- The planner's description documents the thread-record convention: a
  record covering a thread carries its latest message's
  `internet_message_id` at top level. Ids nested under other keys are not
  read, by design: the planner has no YAML dependency.

### Process
- Implemented by Codex through the co-pilot card loop (q4m8vd) from a
  test-first spec; one line changed at merge so the planner reads a
  record's id with the same helper as export dedupe.

## [2.10.1] — 2026-10-26

### Fixed
- **`migrate_correspondence`'s `upgrade` deleted hand-written sections**
  (6v3d56, high). It re-exported the message from Graph and replaced the
  whole file, so anything a person had written below the mail body went
  with it. Found by a dry test against a real folder on a throwaway
  branch: 6 of 18 old records carried summaries and action tables.
  `upgrade` is now a front-matter-only rewrite like `backfill-id`:
  `timestamp: X` becomes `generated: {by: "ckm365/<version>", at: X}`,
  `exported_by` is dropped, and every byte after the closing fence is
  kept. No Graph call. On the folder that found the bug the change is
  exactly two lines out and one in per record, body identical for all 18.
  The dry-run detail now says "body kept". The `pair` lookup no longer
  tries a record's own mailbox first (only `upgrade` had one, and it no
  longer looks anything up); it uses the selected mailbox.

## [2.10.0] — 2026-10-26

### Added
- **Correspondence migration helper** (mr31re), two read-tier tools in
  the new `tools/mail/migrate.py`, for folders built before dedupe and
  OKF v0.2:
  - `plan_correspondence_migration(dir)`: local only, no Graph, no
    writes, no recursion. Classifies every `.md`/`.markdown`/`.txt`
    record (OKF v0.2, v0.1, hand-written, no front matter), `.eml` and
    `.msg`, pairs records to raw mail by RFC 5322 Message-ID (brackets
    optional), flags duplicates first-wins in name order, and proposes
    one action per file: `none`, `upgrade`, `backfill-id`, `pair`,
    `flag-duplicate`, `manual` (with the reason). Other suffixes are
    counted, subfolders listed, never entered.
  - `migrate_correspondence(dir, actions=None, dry_run=True)`: applies
    `upgrade` (re-render an OKF v0.1 record in place), `pair` (write the
    record beside a lone `.eml`, refusing a taken name) and
    `backfill-id` (add the Message-ID a hand-written sidecar lacks, from
    its same-stem `.eml`, keeping the body byte for byte). Messages are
    located with `$filter=internetMessageId eq '<id>'`, first in the
    record's own `mailbox`, then the caller's. The default dry run does
    the lookups but writes nothing, so it can report `not-found`. Never
    deletes; idempotent; one file's failure does not stop the rest and
    leaves no residue. Fenced by `CKM365_DOWNLOAD_ROOT`.
  - Verified: 37 offline tests; the planner run read-only over four real
    correspondence folders (58-620 items, under 0.2 s each; zero
    duplicates, 18 v0.1 records per folder, 47 lone `.eml` in the
    largest). The Message-ID filter verified live on both delegated
    tenants: resolves across folders from the mailbox root, finds mail
    under an hour old, zero rows for an unknown id. Sub-five-minute
    arrival not measured; subject filters lag there, so `not-found`
    says "may not be indexed yet".
- The Message-ID helpers in `export.py` (`id_key`, `front_matter_id`,
  `eml_id`) are shared names now, and the record rendering is a shared
  helper the apply step reuses. No behaviour change.

### Changed
- The offline suite no longer touches `~/.local/state/ckm365`: a
  conftest points `XDG_STATE_HOME` at a temp dir. Needed for any sandbox
  with a read-only home; it was also never right for a test suite to
  reach the directory holding real token caches.
- The live export test sliced a record's front matter on bare `---`,
  which a message whose description contains a dash run defeated; it now
  partitions on the closing fence. Test only.

### Process
- First release with Codex as co-pilot (omni's copilot card loop; see
  AGENTS.md "Codex as co-pilot"): three cards, each a test-first spec
  on main. Codex implemented; Claude designed, reviewed and merged.

## [2.9.0] — 2026-10-26

### Added
- **Message-ID dedupe on `export_message`** (4qn81m): a new `dedupe_dir`
  argument checks whether that folder already holds the message before
  writing. On a hit nothing is written and the tool returns
  `{"already_exported": "<path>", "internet_message_id": ...}`;
  `force=true` writes anyway.
  - The key is the RFC 5322 Message-ID, not the Graph id. The Graph id
    differs in every mailbox holding a copy and changes on a move, so two
    sessions exporting from the sender's Sent Items and a cc'd mailbox
    could not tell they had the same message.
  - The scan reads the front matter of the folder's `.md`/`.markdown`/
    `.txt` files and the headers of its `.eml` files, not subfolders. A
    hand-written sidecar matches with or without angle brackets.
  - It runs before the overwrite check, so re-running an export that
    already landed answers "already exported" instead of failing.
  - `dedupe_dir` is fenced by `CKM365_DOWNLOAD_ROOT` like the destination.
  - Every successful export now returns `internet_message_id` as well.
- **`internet_message_id` on every `list_messages` row** (and on delta
  rows from `list_new_messages`): an agent can grep its folder before
  fetching anything. Measured cost +~105 bytes/row (+10-11%) on both
  tenants. The field moved from `Message` up to `MessageSummary`;
  `Message` keeps it by inheritance.

- **`ckm365 audit`** (CKM-54): a read-only audit of mailbox access that
  runs at whatever scope this machine's credentials allow. It covers three
  sources:
  - the profile's own token: live probes, and the "why isn't it working" findings
  - Entra/Azure via `az`: roles, owned apps, consents and Azure RBAC. With
    an org role it becomes a tenant sweep: role holders, PIM availability,
    every app with Graph or Exchange application permissions, and
    tenant-wide consents. `--user` audits named accounts.
  - Exchange Online via `pwsh`, opt-in with `--exchange` (device-code
    sign-in): FullAccess, SendAs and folder delegation on the mailbox, plus
    admin role groups, app role assignments and a tenant FullAccess sweep.

  Sections it can't run print their enable steps. Output is text or
  `--md`, and the exit code is 1 on any RISK finding. See
  `docs/access-audit.md`.

### Fixed
- The live export test still asserted the `timestamp:` line that v2.8.0
  removed, so it could not pass against v2.8.0. It now checks `generated`.

### Verified
- Offline suite green. Live suite 14/14 on both tenants, including a new
  dedupe round trip: a draft exported to `.md`, then re-exported as `.md`
  and `.eml` into the same folder, both answered `already_exported` and
  wrote nothing. `live-smoke.py` and a delta bootstrap OK on both.

## [2.8.0] — 2026-09-16

### Changed
- **`export_message`'s record is now Open Knowledge Format v0.2** (was
  v0.1). The one v0.2 breaking change that touches this document is
  `timestamp` → `generated: {by, at}`; `by` follows v0.2's actor convention
  (`ckm365/<version>`), which absorbs the old `exported_by` extension key,
  so the upgrade REMOVES a field rather than adding one.
  `generated.at` is the MESSAGE's own time, not the moment of export. OKF
  defines it as when the content last meaningfully changed, and the record
  is a pure projection of one immutable message — it cannot change after
  the message arrived. Export time would be both less true and would break
  the determinism the `.md` format promises.
  **This changes existing records**: a re-export produces a diff on the
  `timestamp`/`exported_by` lines once. Consumers reading `timestamp`
  should read `generated.at`; v0.2 permits falling back to `timestamp` on
  older documents, so both generations stay readable.

### Deliberately not added
v0.2's other new families are omitted, and the omissions are pinned by a
test so a later "completeness" edit has to argue with it:
- `sources` — v0.2 moves citations there, but we never had any. The concept
  IS the email rather than something derived from other material, and
  `resource` already points at it; an entry would restate it and nothing more.
- `verified` — its ABSENCE is the honest signal, putting the record in
  v0.2's "unverified" trust tier, which is what a machine export with no
  human confirmation is.
- `status` / `stale_after` — `status` defaults to `stable`, and archived
  mail does not go stale.
- `okf_version` — v0.2 declares it in a bundle-root `index.md`. We write
  single documents INTO someone else's bundle, so stamping a version on a
  leaf file would claim authority over a bundle we do not own.

Verified live on a real mailbox: the front matter parses, carries a
non-empty `type` (v0.2 conformance), `generated.at` equals the message's
received time, every omitted family is genuinely absent, and a re-export is
byte-identical. Offline 170 passed, 15 skipped.

## [2.7.0] — 2026-09-16

Fixes the compose loop, which had never once worked against real Graph, and
lifts the attachment ceiling that blocked two client deliverables.

### Added
- **`create_persona_reply`** (write tier, CKM-45) — reply to a message AS a
  shared mailbox, correctly threaded, when the original was delivered
  somewhere else. This is the agent-persona case, and no existing tool could
  do it: Graph sets `from`/`sender` on a JSON draft to the SIGNED-IN USER, so
  persona mail went out under a person's name; `In-Reply-To`/`References`
  cannot be PATCHed at all (400 `InvalidInternetMessageHeader`, `x-` only);
  and `createReply` only works on a message already in the mailbox you are
  replying from, which the persona's never is because counterparties write to
  the human. Composing with `create_draft` and an "RE:" subject started a new
  conversation in the counterparty's client.
  It builds the reply as RFC-5322 and imports it, which Graph accepts while
  preserving `From`, `Message-ID`, `In-Reply-To` and `References` verbatim —
  the one route that keeps authorship AND threading. Parts are base64, never
  quoted-printable, because QP soft line breaks come back through Exchange
  mangled and silently eat a character mid-word. Your text is fenced, so
  `revise_draft` works on the result. Still draft-only; nothing is sent.
- **`Graph.request(content=...)`** — a raw request body for the rare endpoint
  that does not take JSON (the MIME import above). Mutually exclusive with
  `json=`. Until now a non-JSON body meant dropping out of the wrapper
  entirely, which cost the parsed `GraphError` and the 429 retry.
- **`add_attachment` now takes files up to 150 MB** (CKM-43), streaming
  anything over 3 MB through a Graph upload session. ONE entry point: the
  path is chosen by size and callers do not have to know which ran. The file
  is read a chunk at a time straight off the disk and never base64'd, and
  the size is taken with `stat()` rather than by reading the file, so an
  oversized file is refused without being loaded.
  The chunk PUTs go to the PRE-AUTHENTICATED `uploadUrl`, so they carry no
  bearer and cannot use `Graph` — they have their own bounded retry and
  resync to the `nextExpectedRanges` Graph reports rather than trusting our
  own byte counter, which is the entire reason upload sessions exist. A
  chunk that keeps failing raises with its byte offset instead of leaving a
  half-uploaded attachment looking fine. `CKM365_ATTACH_ROOT` confines both
  paths. Over the ceiling the error says whose limit it is — the complaint
  that surfaced this was "in Outlook I can add up to 50 MB".

### Fixed
- **`revise_draft` prepended instead of replacing, on every draft ckm365
  had ever composed** (CKM-48). The compose fence was a pair of HTML
  comments, and EXCHANGE STRIPS EVERY COMMENT INSIDE `<body>` when it
  stores a body — so the fence was gone the moment the draft was saved,
  `revise_draft` found nothing to replace, and its "unfenced" fallback
  inserted at the top instead. Twice in one session that left TWO complete
  versions of a message in a client-facing draft, the stale one naming the
  wrong attachment version. `verify_message` had been reporting it all
  along as `boundary: "quote"`; nobody read it.
  The fence is now a pair of empty sentinel divs
  (`<div id="ckm365-body-start">`), modelled on the `appendonsend` marker
  Graph itself uses. Measured on both tenants, PATCH then GET: comments and
  conditional comments vanish; an `id`, a `class` and a `data-` attribute
  all survive verbatim.
- **`verify_message["signature"]` was always false** for a ckm365-applied
  signature, same root cause — it keyed on the signature comment.
- The defect was never reply-specific despite CKM-48's title:
  `create_draft` and `create_forward_draft` fence through the same helper
  and were equally affected.
- **`export_message` tagged Send-As mail `inbound`** (CKM-45, the third bug
  in that cluster). Direction came from `sender == mailbox`, but a message
  sent as a shared mailbox lands in the HUMAN's Sent Items with the shared
  mailbox as sender — so the persona's own outbound mail was tagged inbound,
  and anything filtering an archive on direction silently got the wrong set.
  Which folder the message is in is now authoritative, with the sender
  comparison kept as the fallback outside Sent Items. `Message` gains
  `parent_folder_id` to support it.
- **`verify_message["quoted_thread"]` was a false negative on any reply to
  a PLAIN-TEXT original** — a separate defect, found while verifying the
  above because one tenant's newest mail was HTML and the other's was
  plain text. Graph seeds those two cases quite differently: an HTML
  original gets `divRplyFwdMsg` and an `<hr>`, a plain-text one gets the
  quote wrapped in `<div class="PlainText">` with `<br>` breaks and none of
  the five markers `verify_message` knew. It reported "the quoted thread is
  gone" on drafts whose quote was perfectly intact, which on a pre-send
  check invites discarding a good draft.

### Changed
- **`revise_draft` now REFUSES a draft with no fence** rather than silently
  inserting at the top. If it returns, it replaced. Pass the new
  `insert_if_unfenced=True` for a draft ckm365 did not compose (one written
  in Outlook), where inserting and fencing is the sensible thing. This is
  the one behaviour change to the SemVer'd surface: a call that used to
  succeed by producing a duplicated body now raises `ValueError`.

### Verified
- `scripts/draft-cycle-smoke.py` run live on BOTH tenants and passing for
  the first time — `boundary=fence`, revision replaces in place, quoted
  history and attachment round trip intact, draft discarded with a 404
  confirming no residue. It printed `boundary=quote` and WRITE SMOKE FAILED
  against 2.6.0, which is how the fix was confirmed rather than assumed.
- New offline regression test whose PATCH mock STRIPS in-body comments the
  way Exchange does. Every other mock in the suite echoes the body back
  unchanged, which is exactly why 153 green tests never saw this. Confirmed
  the new test fails against the old comment fence and passes against the
  new one. 155 passed, 15 skipped.

### Documented
Three Graph behaviours found the hard way during a live agent-persona
outbound cycle, written down where the next agent will hit them.
- **Graph will not let you set `In-Reply-To`/`References` on a draft**
  (`400 InvalidInternetMessageHeader`, `x-` prefixes only) — so threading
  cannot be added after a draft is created, and an agent persona replying
  from a shared mailbox has no JSON route to a threaded reply at all.
- **MIME import is the way through, and it does both jobs.** POSTing a
  base64 RFC-5322 message to `mailFolders/drafts/messages` preserves
  `From`, `Message-ID`, `In-Reply-To` and `References` verbatim, putting a
  correctly-attributed, correctly-threaded draft in the shared mailbox's
  own Drafts. New **Recipe 4** in `docs/graph-direct.md`. Related dead end
  recorded too: importing the *counterparty's* message to reply to locally
  fails, because imports arrive `isDraft: true` and `createReply` then
  returns `400 ErrorInvalidReferenceItem`. Recipe 4 is the one recipe that
  does NOT go through `Graph` — `request()` carries `json=` only — so it
  spells out what that costs (the parsed `GraphError` and the 429
  `Retry-After` retry; check the status code or every failure arrives as
  `KeyError: 'id'`) and what it does not (the 503/504 budget never applied:
  POST is excluded from `_IDEMPOTENT` by design, because a re-POSTed import
  would leave two drafts).
- **Encode MIME parts base64, never quoted-printable.** Python's
  `EmailMessage` defaults to QP; its soft line breaks come back through
  Exchange mangled, silently eating a character mid-word
  (`set the brief` → `set =he brief`). Invisible in draft listings —
  read the stored body back and assert on it.
- **`export_message` hides inline images.** `hasAttachments` is false when
  every attachment is inline, so the `.md` record carries no manifest and
  leaves bare `[cid:...]` markers — it reads as complete while missing
  what may be the entire content of the message (an annotated slide, a
  pasted screenshot). Noted on the tool; fix tracked in CKM-44.

Tool docstrings for `create_draft`, `create_reply_draft` and
`export_message` carry the practical version of each, since those
docstrings are what agents actually read.

## [2.6.0] — 2026-08-19

Closes the compose → send → verify loop (CKM-42, option A of CKM-41).
Five thin tools and one profile key, aimed squarely at the eight
Graph-direct scripts a real outbound cycle needed on 2026-08-18. No new
Graph scope, no consent prompt, no tenant-wide operation.

### Added
- **`revise_draft`** (write tier) — rewrite the text YOU wrote in a draft
  and keep the quoted history and the signature. Draft bodies composed by
  ckm365 are now FENCED with HTML comments
  (`<!--ckm365:body-->` / `<!--ckm365:signature-->`, invisible in every
  mail client), and `revise_draft` replaces what is inside the body fence.
  On an unfenced draft — written in Outlook, or created before this
  version — it inserts at the top of `<body>` and fences that, so the next
  revision replaces properly.
  **This never worked. See 2.7.0 (CKM-48): Exchange strips HTML comments
  inside `<body>`, so the fence was gone the moment it was stored and
  every revision took the insert path.** Caller HTML containing a marker is refused,
  so the fence cannot be forged from the inside.
- **`signature_html`** on a profile in `profiles.toml` (max 8 KB, TOML
  multi-line literal) — appended below your text by `create_reply_draft`,
  `create_forward_draft` and `create_draft`, in its own fence, so revising
  the text above never disturbs it. `signature=False` skips it for one
  call. Local by design: Outlook's roaming signature would need
  `MailboxSettings.Read`, a scope this app deliberately never requests.
- **`discard_draft`** (write tier) — throw away a draft, refusing anything
  that is not one. Graph moves a deleted message to Deleted Items rather
  than purging it, so it stays recoverable; `move_message`'s refusal to
  delete delivered mail is unchanged. Switching a reply to a reply-all is
  discard + `create_reply_draft(reply_all=True)`, since Graph fixes the
  recipients when it seeds the draft.
- **`remove_attachment`** (write tier) — `add_attachment`'s inverse,
  drafts only, selecting by `attachment_id` or exact `name` with the same
  never-a-silent-first-match rule as `download_attachment`. Any kind can
  be removed (removal needs no bytes, unlike downloading).
- **`verify_message`** (READ tier) — the pre-send check, in one call:
  recipients, attachment names/sizes/kinds/inline flags, whether the
  quoted thread survived, whether the signature is still there, the text
  you wrote as plain text (capped at 4000 chars), and the non-ASCII
  characters in it with counts — the smart-quote check, reported and never
  corrected. `boundary` says whether that text was told apart exactly
  (`fence`) or by falling back to the signature/quote markers. Works on
  the sent copy as well as the draft.

### Changed
- `update_draft`'s docstring now says plainly that `body_html` replaces
  the WHOLE body and points at `revise_draft`; it remains the tool for
  subject and recipients.
- `require_draft` takes the caller's `$select` and headers, so the
  draft guard doubles as the read-before-write instead of costing a
  second GET.
- `_select_attachment` no longer refuses non-file attachments; that rule
  moved to the download path, where it belongs.
- `scripts/draft-cycle-smoke.py` walks the whole loop (seed → verify →
  attach → revise → remove → discard) through the tools, and no longer
  deletes its draft with a raw Graph `DELETE`.
- `docs/graph-direct.md` opens with "check there is not already a tool"
  and a table of the hand-rolled calls that now have one. Part of the
  2026-08-18 friction was DISCOVERABILITY, not missing capability: one
  script archived a message from `/$value` when `export_message` already
  did that job better.

### Verified
- 153 offline tests pass (19 new in `tests/test_mail_compose.py`: fenced
  revision keeps quote and signature, unfenced fallback, forged-marker
  refusal, If-Match on revision, draft-only guards on discard and
  attachment removal, ambiguous-name refusal, and every field
  `verify_message` reports including the inline-attachment case Graph
  reports as `hasAttachments: false`).
- Two live tests added to `tests/test_live.py` (the compose loop end to
  end with a residue check, and the draft-only guards against real Graph)
  — env-gated as always, and NOT yet run.
- NOT yet live-verified: neither those nor
  `scripts/draft-cycle-smoke.py` has been run against a real mailbox.
  Offline mocks have missed real Graph behaviour before — run it before
  relying on the loop.

## [2.5.1] — 2026-08-11

Housekeeping only: no tool, signature, or behaviour changed.

### Changed
- **`tools/mail.py` is now `tools/mail/`**, split at the seams it had
  grown: `common` (paths, Prefer headers, the draft guard, `/$batch`
  fan-out), `disk` (local-disk discipline), `read`, `attachments`,
  `export`, `drafts`, `triage`. The file had passed 1000 lines, which
  CLAUDE.md names as the signal to stop and restructure; no module now
  exceeds ~265. `ckm365.tools.mail` re-exports every tool, so the
  SemVer'd import path and the import-contract test are untouched —
  import from the package, never a submodule.
- The move was mechanical and is checked as such: an AST comparison
  proves all 48 definitions are identical to their pre-split form, modulo
  the shared helpers that dropped a leading underscore (`message_path`,
  `apply_each`, `write_target`, …) now that they cross module lines.

### Fixed
- `create_draft` had no offline test that reached its Graph call — the
  gating test stops at `WriteDisabled` — so a missing import in that path
  was invisible to 133 offline tests and reachable only live. The split
  surfaced it; there is now a test that asserts the POST URL and body.

### Board hygiene
- Scrubbed real tenant profile names from six issues and a client
  engagement plus a person's name from CKM-32: the PUBLIC-repo rule
  forbids them and board history had accumulated them anyway.
- Repaired four issue files written in v1.2.0 that did not parse as YAML
  (an unquoted `details:` carrying a `": "`). All 40 issues now parse and
  every `column` matches its directory.

## [2.5.0] — 2026-08-11

Correspondence that agents can actually search, and the first end-to-end
test of the send tier. 32 tools total.

### Added
- **`export_message`** (CKM-39, read tier): writes one message to a file,
  with **the extension choosing the format** — one source of truth, and
  the caller states intent naturally.
  - `.md` / `.markdown` / `.txt` — a GREPPABLE record, and an **Open
    Knowledge Format v0.1 document** (openknowledgeformat.com): YAML front
    matter carrying OKF's `type`/`title`/`description`/`resource`/`tags`/
    `timestamp`, then mail-specific extension keys (from, to, cc, mailbox,
    message ids, bulk and auto-reply flags), the body as PLAIN TEXT, and
    an attachment manifest carrying each `attachment_id` so
    `download_attachment` can fetch the bytes. Deterministic — re-exporting
    the same message produces the same file, so git shows no diff.
  - `.eml` — the raw MIME exactly as Graph serves it, for an evidence
    archive.
- **Live send-cycle test** (CKM-40), `tests/test_live_send_cycle.py`: the
  send tier end to end — draft + attachment → `send_draft` → poll for
  delivery → `download_attachment` off the DELIVERED copy and compare
  bytes → `create_reply_draft(reply_all=True)` → send → poll for the
  reply. Double-gated (`CKM365_LIVE_ACCOUNT` **and** `CKM365_LIVE_SEND=1`),
  self-addressed only (asserted before anything is sent), zero residue.
  The whole cycle runs in ~20s on both tenants.

### Fixed / documented
- **Three silent Graph subject-filter traps**, all found by the new
  send-cycle test, all returning zero rows — indistinguishable from "there
  is no such mail":
  - `$filter=subject eq '<exact subject>'` never matches, even when the
    subject is byte-identical. Reproduced on a message the test had just
    sent and received, where `startswith` and `contains` matched it in the
    same call sequence.
  - `contains(subject,'…')` returns nothing once the folder is large: it
    matched on a small mailbox and never matched in a 93k-message inbox
    where `startswith` matched immediately.
  - **Even `startswith(subject,'…')` lags delivery.** A reply delivered at
    23:22:09 stayed invisible to it for the remaining five minutes of a
    poll, and the same query found it eleven minutes later. Subject
    predicates read an index that trails the folder; an unfiltered
    newest-first listing sees the message at once. This one cost two
    ten-minute red herrings ("slow tenant") before it was pinned down —
    the cycle now runs in ~20s on the mailbox that appeared to be slow.

  Consequence, now documented in `list_messages`' docstring, `AGENTS.md`
  gotchas and `docs/graph-direct.md`: prefer `startswith` for searching,
  and NEVER poll for just-arrived mail with any subject filter — list
  newest-first and match client-side, or use the delta-based
  `list_new_messages` / `wait_for_message`, which see it immediately.

### Notes
- **`.eml` alone could not do the job, and that is why `.md` exists.**
  Exchange base64-encodes body parts, so a raw `.eml` frequently contains
  none of the words in the message. Measured over 10 real messages across
  both tenants: a distinctive word from each message's own preview was
  found in the `.eml` 7 times out of 10, and in the `.md` record 10 out of
  10 — at 4-7x smaller files (1.8-40 KB vs 8.6-289 KB). A repo of base64
  defeats the point of keeping correspondence beside the work.
- **OKF by default, not behind a flag.** OKF permits extension keys, so
  one format can be both an OKF document and a full mail record — a flag
  would buy two code paths and two things to test for no gain. Where OKF
  has a name for something (`title`, `timestamp`, `resource`), OKF's name
  is used and nothing is written twice. The direction tag is OMITTED when
  Graph has no sender (an unsent draft): calling that "inbound" would be a
  lie in the one field an index groups on.
- **No `.msg`.** Outlook's format is proprietary OLE compound binary, no
  Graph endpoint produces it, it is not greppable, and writing it would
  need a third-party dependency — three strikes against, one of which is
  a hard rule here.
- **Graph does the HTML→text conversion**, via the `Prefer:
  outlook.body-content-type="text"` header `get_message` already uses. No
  local HTML stripping, no new dependency, and the text matches what
  Outlook itself would show.
- **Attachment bytes are never written by an export.** The record names
  them and carries their ids; `download_attachment` fetches them
  deliberately. A `.eml` embeds them because MIME does.
- **Front matter is quoted defensively**: a subject full of colons,
  quotes or newlines cannot break the YAML or inject a second `subject:`
  key — control characters are stripped and scalars are escaped.
- **`tests/test_live.py` keeps its "never sends" invariant** — the send
  cycle lives in its own file behind its own env gate, so the default live
  suite is still safe to run anywhere.
- Out of scope, per the issues: bulk/threaded export, downloading
  attachments as a side effect of an export, and sending to any third
  party from a test.

## [2.4.0] — 2026-08-11

The gap that got hit twice in live engagements (CKM-32): the server could
LIST attachment metadata and ATTACH a local file to a draft, but there was
no way to get an attachment OUT of a message. Both hits were ~3 MB
documents — a counterparty .xlsx for analysis, then a 2.96 MB .docx
meeting transcript in SENT ITEMS that had to land in an engagement repo —
and both were worked around with a throwaway script. 31 tools total.

### Added
- **`download_attachment`** (CKM-32, read tier): saves one attachment of a
  message to a file on the server's disk. The bytes stream from Graph's
  `/attachments/{id}/$value` straight to the file and NEVER pass through
  agent context — the point is to put a document in a repo, not a
  base64 blob in a transcript. Select by `attachment_id` or by exact
  `name`; a shared name is an error listing the candidate ids, never a
  silent first match. `dest_path` may be a file path or an existing
  directory (the attachment names itself, separators stripped).
- **`Graph.download(path, dest)`**: the streaming binary path, with the
  same auth, error and retry policy as every other call. `content()` is
  text-only and would corrupt a .docx — that trap is now closed.
- **`Attachment.kind`**: Graph's `@odata.type` minus the
  `#microsoft.graph.` prefix, so `list_attachments` says which
  attachments are downloadable at all.
- **`docs/graph-direct.md` rewritten** as the escape-hatch guide for
  endpoints with no tool: how to get credentials without minting a token
  (`Ctx.create` → `ctx.target`), recipes for JSON / batch / raw bytes,
  how to read a 403, and a per-resource index into Microsoft's API
  reference plus Graph Explorer. `list_accounts`' description and
  `graph.py` now point at it, so both an MCP-only agent and someone
  reading the code land in the same place.

### Notes
- **No new consent.** `Mail.Read[.Shared]` already covers
  `/messages/{id}/attachments` — a read-tier server can do this today.
- **Read tier, despite writing bytes.** The tier ladder gates what
  happens in the TENANT; this only reads there. The local write is
  confined by `CKM365_DOWNLOAD_ROOT`, falling back to
  `CKM365_ATTACH_ROOT` so an operator who fenced the read side gets the
  write side fenced by the same setting.
- **One code path, not two.** The sketch proposed inline `contentBytes`
  below ~3 MB and `$value` streaming above it. Streaming always is
  simpler, has no threshold to get wrong, and never buffers a file in
  memory; both real-world hits sat exactly on the boundary that a
  threshold would have introduced. Live-verified on 4.9 MB and 11.9 MB
  attachments.
- **Sent items behave identically** — verified on both tenants.
  Attachments hang off the message id, so no folder appears in the URL at
  all; that is now an offline assertion as well as a live test.
- **Attachment `size` is not the file size** (measured, both tenants): it
  counts the MIME-encoded attachment including headers, running +210-230 B
  on synthetic files and up to ~3.8 KB on real mail. Treat it as an upper
  bound; the tool reports what actually landed.
- **`@odata.type` survives `$select`** — it is OData control information,
  not a property, so a five-field listing still says whether each
  attachment is a fileAttachment. That makes refusing an itemAttachment
  (an embedded message) or referenceAttachment (a cloud link, no bytes in
  the mailbox) cheap, with a reason instead of a broken file.
- **Safety defaults**: never overwrites an existing file; a failure
  part-way leaves no residue (bytes land in a `.part` file that is
  renamed only on success); attachment-derived filenames are reduced to a
  bare name (both separator kinds, control characters stripped) before
  the root check; the log line carries ids, counts and byte totals only —
  never the filename, which can name a counterparty and a project.
- Out of scope, per the issue: bulk "download all attachments",
  attachments on calendar events, and any parsing of what was downloaded.

## [2.3.0] — 2026-08-05

Two gaps a downstream consumer hit on the same triage design (CKM-37/38):
message listings could not say who a message was addressed TO, and nothing
could say whether it was bulk or machine-sent. 30 tools total.

### Added
- **`to` and `cc` on every listing row** (CKM-37): `MessageSummary` gains
  them and `list_messages` selects them, which unblocks two things at
  once. In **sentitems** the sender is always the mailbox owner, so the
  recipient IS the correspondent — "who does this user actually email"
  was previously unanswerable from the one folder that knows. And in a
  mailbox **shared by two parties**, the address a message was delivered
  to is the strongest available signal for which party it belongs to;
  the fallback (subject and counterparty-domain heuristics) was weakest
  exactly where being wrong costs most, since different retention and
  disclosure expectations attach to each party.
- **`get_message_headers`** (CKM-38, read tier): a CURATED subset of a
  message's internet headers for many messages at once —
  `List-Unsubscribe`, `List-Id`, `Precedence`, `Auto-Submitted`,
  `X-Auto-Response-Suppress`, `Return-Path` — plus derived `is_bulk` and
  `is_auto_reply` flags. Takes a LIST of ids and batches 20 to a round
  trip, the same convention as the triage tools, but only reads.
  `get_message` carries the same curated projection for a single message.

### Notes
- **No new consent.** `toRecipients`/`ccRecipients`/`internetMessageHeaders`
  are ordinary message properties under `Mail.Read[.Shared]`; a read-tier
  server needs nothing more.
- **Named fields, not a caller-supplied `$select`.** CKM-37 offered both.
  Named fields won: models own their `$select` here, so a caller-driven
  projection would make the return shape dynamic, push Graph's own field
  names into consumer code, and hand an agent a way to request fields
  (bodies, headers) that these tools deliberately keep off list rows. The
  addition is additive on a pinned API; `Message.to`/`.cc` keep their
  names and simply move to the base class.
- **Measured before deciding against an opt-in flag.** Recipients cost
  **+141 bytes/row (+17%)** over 100 real inbox rows on each of two
  tenants (848→988 and 830→970 B/row). That is not enough to justify a
  flag on every call, so `list_messages` has none; if a caller paging
  thousands of rows disagrees, that is a new issue with a number attached.
- **`bcc` stays off listings**: Graph populates it only on the sender's
  own copy, so it would be an empty column on nearly every row.
  `get_message` still returns it.
- **Header values are UNTRUSTED, curated or not.** A forged
  `List-Unsubscribe` proves only that someone wrote one. They are for
  classification and prioritisation — never authorisation or trust. The
  raw values are returned alongside the derived flags precisely so the
  derivation can be audited and overridden. Values are stripped of
  control characters (a header must not inject line breaks into a log or
  a context) and capped at 200 characters with a trailing `…`; live
  sampling showed only `List-Unsubscribe` ever exceeds that (mean ~330,
  max 543 chars).
- Out of scope, per the issues: recipient-based server-side filtering,
  address-book resolution, full header dumps, DKIM/SPF/DMARC results, and
  header-based filtering (Graph does not support it).

### Graph facts learned live (the issue's sketch was wrong)
- **`internetMessageHeaders` IS returned on a collection GET** when
  explicitly `$select`ed — CKM-38 assumed it was not, and that assumption
  was the reason it demanded a per-message design. Verified on both
  tenants: 25/25 rows populated, 47–86 headers each. What makes it
  unsuitable for `list_messages` is therefore **volume, not N+1**: those
  rows cost ~10.6–11 KB each, roughly 11× a summary row. So the tool is
  still deliberate and explicit, but the reason changed, and a caller who
  wants headers for a whole folder now has a cheaper route available if a
  future issue wants it.
- `/$batch` accepts `$select` in sub-request URLs (20 GETs, 20/20 answered).
- A single-message GET returns the same recipient lists as the collection
  GET for the widths seen live (up to 7 recipients) — no truncation
  observed, though `get_message` remains authoritative.
- Adding `internetMessageHeaders` to `get_message`'s `$select` costs
  ~9 KB on the wire per call (2.5 KB → 11.9 KB on a small message);
  curation means only a few hundred bytes reach the caller.

### Verified (live, both delegated tenants)
- `tests/test_live.py` — **9 passed on each profile**, including the new
  recipients/headers check (read-only, no residue).
- Sent Items really answers the correspondent question now: 25/25 rows
  carried `to`, yielding 11 and 58 distinct correspondents from one call.
- Alias routing is resolvable: 25 inbox rows carried 12 and 15 DISTINCT
  delivered-to addresses, and 21/25 and 20/25 rows were addressed to
  something other than the mailbox's primary address.
- Headers beat the subject regex they replace: over 25 real inbox
  messages per tenant, `is_bulk` found 7 and 14, of which a
  representative subject regex missed 7 and 6 — while producing 5 false
  positives of its own on one tenant. `is_auto_reply` found 0 and 7.
- `scripts/live-smoke.py` (both tenants, one with `--triage`) and
  `scripts/draft-cycle-smoke.py` still pass — the latter matters because
  `Draft.SELECT` now includes the header property and is used on PATCH.
- Offline suite: 114 passed (was 101).

## [2.2.0] — 2026-08-05

The mail **triage** slice, filed from a real triage task that hit every one
of these gaps in one sitting (CKM-33/34/35/36). 29 tools total.

### Added
- **Read state, batched** (CKM-33): `mark_read` / `mark_unread` take a
  LIST of message ids and return `{"ok", "failed": [{"id", "error"}]}`.
  Batch is the point, not a convenience — the run that motivated this
  touched 25 messages, which per-message tools would make 25 round trips
  and 25 approval prompts. Read state and folder stay independent: the
  mail does not move.
- **Flags** (CKM-34): `flag` (optional `due`/`start`), `unflag`,
  `complete_flag`. A flag with **no date is the default** — an agent
  should not have to invent one. `complete_flag` is deliberately distinct
  from `unflag`: "done" and "never mind" are different triage outcomes.
- **First-class filter predicates** (CKM-35): `list_messages` gains
  `unread_only`, `flagged_only`, `since`, `from_address`, composed into
  ONE server-side `$filter`. All four push to Graph — none degrades to a
  client-side scan. The raw `filter` escape hatch remains and is now
  ANDed in alongside rather than competing with them.
- **`group_by_sender`** (CKM-35, read tier): sender → `{total, unread}`
  for a folder, projecting `from,isRead` only, so no subject, preview or
  body crosses the caller's context. Establishing "six automated senders
  are ~40% of this inbox" previously cost 1500 messages of context; it is
  now one call. Live: 500 messages → 148 senders in one round of paging.
- **`move_message`** (CKM-36): files messages into a well-known folder or
  a folder id, same convention as `list_messages`' `folder`. Returns the
  `{old_id: new_id}` mapping, because a move mints a new id and the old
  one becomes a dead reference. Refuses to create folders implicitly — an
  unknown destination is an error naming the folders that exist. **Delete
  is deliberately absent**: moving to `deleteditems` is reachable here and
  reversible; permanent deletion is not, and does not belong in an
  agent-callable surface.
- `Graph.batch()` — the `/$batch` primitive behind all six write tools:
  20 sub-requests per round trip, re-ordered back into input order (Graph
  answers unordered), per-item failures reported as data rather than
  raised, and throttled sub-requests re-sent once.
- Optional `timezone` key in `profiles.toml`, and `--triage` on
  `scripts/live-smoke.py` (read-only; prints counts and sender DOMAINS,
  never full addresses).

### Fixed
- **Transient 503s outlived the retry budget** (CKM-35): a filtered
  `list_messages` on a large mailbox answered
  `503 ErrorInternalServerTransientError "Cannot query rows in a table"`
  twice in a row and surfaced as a hard failure, forcing a fallback that
  paged 1200–6000 messages to find ~20 and blew a 120s tool timeout. The
  filtered path was never bypassing retry — the budget was simply too
  short: three retries on a 0.2s base all landed inside one blip. 503/504
  now get 5 retries on a 1s base (~6s expected, ~17s worst), while
  throttling keeps the old budget and its `Retry-After` handling.

### Notes
- **No new consent.** Everything here is `Mail.ReadWrite`, already in the
  delegated read-write scope set — a `--write` server needs nothing more.
  Triage is **write tier, never send tier**: read state, flag and folder
  are metadata, and nothing leaves the tenant.
- **Bare dates are never silently UTC** for flags. Zone resolution is:
  an offset in the value → the `timezone` argument → the profile's
  `timezone`; none of those is an error, not a guess, because "due today"
  in the wrong zone is wrong by up to a day. The zone actually used comes
  back in the result. Reading the mailbox's own zone from Graph would
  need `MailboxSettings.Read`, a scope this app deliberately does not
  request — hence the config key.
- **A filter drops Graph's ordering.** Documented on `list_messages` now:
  `$search` cannot combine with any filter, and any `$filter` returns
  results in Graph's default order, so `top` means "N matches", not "the
  N newest". This surprised the caller mid-task.
- Deliberately **out of scope**, per the issues: marking a whole folder
  read in one call, filter-driven (rather than id-driven) state changes,
  reminders, categories, copy, cross-mailbox moves, folder creation, and
  cross-folder search.

### Verified (live, both delegated tenants)
- `tests/test_live.py` — 8 passed on each profile, including the new
  triage cycle (read state → flags with and without dates → move →
  delete) run against a message the suite creates, so no real mail is
  touched, and the residue 404 check still passes.
- Partial failure proven against Graph: a real id batched with a bogus one
  returns `ok=1` plus one `failed` entry, not a dead batch.
- `scripts/live-smoke.py --triage` on both tenants: `isRead eq false` —
  the exact filter that 503'd — now returns server-side, and
  `group_by_sender` scanned 500 messages into 148 / 106 senders.
- Offline suite: 101 passed (was 73).

## [2.1.1] — 2026-08-01

### Fixed
- **Teams reads 400'd on first live use**: `/me/joinedTeams`,
  `/teams/{id}/channels`, and `/teams/{id}/installedApps` all reject
  `$top` ("Query option 'Top' is not allowed") — only the `/teams`
  collection accepts it. The three calls now send no `$top` and the
  caller's `top` is applied client-side by `pull()`/`paged()`, which
  already caps results and stops paging. `$select`/`$expand` are
  unaffected. Offline mocks accept any query string, so this was
  invisible until the consent tier existed and the reads ran for real —
  a regression test now asserts no `$top` is ever sent, and that the
  client-side cap still truncates.

### Verified (live, delegated profile)
- `list_teams` → 2 teams, `list_channels` → 1 channel,
  `list_installed_apps` → capped at the requested 10 of 63 available
  (proving the client-side cap).
- Negative: the app-only profile — which holds ZERO Graph application
  permissions by design — is refused Teams with 403. Exchange RBAC does
  not cover Teams, so that refusal is the whole app-only story here.

## [2.1.0] — 2026-08-01

### Added
- **`teams` preset — read-only Teams discovery** (CKM-25, the option-(c)
  slice from the CKM-24 decision): `list_teams`, `list_channels`,
  `list_installed_apps`, plus `Team`/`Channel`/`InstalledApp` models.
  Turns names into the team/channel ids that downstream systems
  otherwise hard-code in env vars. 22 tools total.
- `scripts/add-teams-scopes.sh` — the separate, deliberate consent tier
  (delegated `Team.ReadBasic.All`, `Channel.ReadBasic.All`,
  `TeamsAppInstallation.ReadForTeam`), dry-run by default, **merging**
  into the app's existing permissions rather than replacing them, with
  the usual grant-verified consent loop.
- `scripts/live-smoke.py --teams` — exercises the three reads and
  reports a missing consent tier as a skip, not a failure.

### Notes
- **Teams consent is never implied by mail/calendar.** The preset has no
  write or send tier, and its scopes live outside the read → `--write` →
  `--enable-send` ladder. `--preset all` also **excludes** teams by
  design (it now means mail+calendar): a preset needing its own consent
  must be named explicitly, so existing sessions gain no tools that would
  403 and no extra schema in their token budget.
- **Auth-mode asymmetry, by design:** delegated tokens list only the
  signed-in user's teams (`/me/joinedTeams`); app-only has no "me" and
  lists every team in the tenant (`/teams`). Exchange
  RBAC-for-Applications does NOT constrain Teams, so there is no
  mailbox-style scope to fall back on — prefer delegated, or use Teams
  resource-specific consent (RSC) per team.
- Bot Framework messaging remains out of scope permanently under the
  CKM-24 decision.
- **Live verification is PENDING the consent step** (tenant-touching, so
  the owner runs it): offline tests and the pre-consent 403 path are
  verified; the post-consent reads are not yet.

## [2.0.0] — 2026-07-31

**Breaking:** pydantic is disconnected from the core (CKM-27). Models in
`ckm365.models` are now **stdlib dataclasses** built via
`Model.from_graph(dict)` — the attribute surface (field names, types,
defaults, nesting) is unchanged, but pydantic-specific methods
(`model_validate`, `model_dump`, …) no longer exist on returned objects.
Core runtime deps are now exactly `httpx` + `msal`.

The disconnect doubled as a first-class-support test, and pydantic
consumers pass it: pydantic v2 treats stdlib dataclasses natively
(`TypeAdapter` schema/validation/serialization — exactly what the MCP SDK
and pydantic-ai do with tool return types). Two new offline tests pin
that contract: a `TypeAdapter(Message)` schema + dump/validate round-trip,
and `MCPServer.add_tool` over all 19 tools with dataclass returns.

Verified: offline suite 63 passed; clean-venv install with NO pydantic
and NO mcp runs a full tool call over `MockTransport` (projection,
`set_graph`, `close`); live suite 5/5 on the delegated profile and
app-only smoke incl. the 403 deny probe — every read path re-verified
against real Graph through the new projections.

## [1.7.0] — 2026-07-31

### Changed
- **`mcp` is now an optional extra, not a core dependency** (CKM-26,
  ClearKan blocker): core installs pull only `httpx`/`msal`/`pydantic`;
  `ckm365[mcp]` adds the MCP SDK (still `>=2.0`) for `ckm365 serve`,
  which now exits with an actionable install hint when the SDK is
  missing. Rationale: the v1.5.0 floor fix was correct but propagated an
  mcp-2.0 pin to pure programmatic consumers — ClearKan's own MCP server
  needs mcp 1.x (`mcp.server.fastmcp` was removed in 2.0), making the
  two uninstallable together while the dep was hard. The dev group
  mirrors the extra so source checkouts (`uv sync` + the live Claude
  Code registrations) serve unchanged.

### Fixed
- **`pydantic` declared as the direct dependency it always was** —
  `models.py` imports it and the blessed API returns pydantic models,
  but it was riding in transitively via `mcp` and a no-extra install
  broke. Caught by the clean-venv acceptance test for this release.

## [1.6.0] — 2026-07-30

App-only mode is real: CKM-5 closed, live-verified end to end on one
tenant with a fully scripted (Jenkins-ready) tenant-automation path.

### Added
- **EXO automation tooling**: `scripts/create-exo-automation-app.sh`
  (one-time bootstrap of a dedicated cert-auth automation app —
  `Exchange.ManageAsApp`, grant-verified consent, Entra directory role
  with a least-privilege `--role recipient-admin` option),
  `scripts/exo-common.ps1` (`Connect-Ckm365Exo`: unattended from
  `CKM365_EXO_*` env, interactive fallback), and idempotent
  dry-run-by-default `scripts/setup-app-rbac.ps1` /
  `teardown-app-rbac.ps1` (RBAC-for-Applications scoping with mandatory
  positive + negative `Test-ServicePrincipalAuthorization` probes). The
  test-mailbox scripts auto-connect through the same helper.
- `docs/toolchain.md` — install requirements for dev box + CI agent
  (incl. the pwsh tarball recipe and why there is no direct REST
  alternative to EXO PowerShell for Exchange admin ops).
- App-only example profile in `profiles.example.toml`.

### Verified (the release's real content)
- **RBAC-only authorization works**: an app-only token with ZERO Graph
  application permissions read the scoped mailbox; an out-of-scope
  mailbox was refused with 403 `ErrorAccessDenied` — the negative test,
  at the Graph layer. No tenant-wide grant exists to argue about in
  enterprise review; `add-app-permissions.sh` stays unused, in reserve.
- Full live suite 5/5 app-only; delta bootstrap + `wait_for_message`
  app-only caught a real cross-profile delivery via token round-trip —
  no behavioral difference vs delegated mode (ClearKan asks 5.1/5.2).
- `Test-ServicePrincipalAuthorization`: `InScope True` (scoped mailbox) /
  `False` (operator mailbox) before any token was minted.

## [1.5.0] — 2026-07-30

ClearKan follow-up release (their v1.4.0 verification report, items 0/A/B),
plus repo cleanup. The Teams migration survey they sent is deliberately
NOT built — it is a design decision first (CKM-24, options a/b/c, owner's
call); nothing lands until that is settled.

### Fixed
- **`mcp` floor was wrong by a major version** (CKM-21): pyproject said
  `mcp>=1.2` but `ckm365 serve` imports `mcp.server.mcpserver`, which only
  exists from mcp 2.0 — installs resolving mcp 1.x imported fine and died
  at serve time. Floor is now `mcp>=2.0` (re-locked); the stale "FastMCP"
  docstring in server.py corrected. Programmatic-API consumers were never
  affected (the mcp import is lazily scoped inside `_serve`).

### Added
- **`Ctx.set_graph(account, graph)`** (CKM-22): the supported seam for
  injecting `Graph(transport=httpx.MockTransport(...))` in consumer
  tests — validates the profile name, swaps under the graphs lock, closes
  any replaced instance. Blessed (README + import-contract test);
  `docs/usage-modes.md` no longer points consumers at the private
  `_graphs` dict.
- **`py.typed`** (CKM-23): PEP 561 marker shipped and verified present in
  the built wheel — consumer type checkers now see the annotations.

### Removed
- Stale phase-0 artifacts: `docs/module-layout-proposal.md` (layout long
  since implemented) and the `tmp/softeria-ref/` reference clone
  (`docs/reference-notes.md` is the surviving record). References updated
  in CLAUDE.md/README.

## [1.4.0] — 2026-07-30

ClearKan-adoption release (their integration requirements, items 3–5).
No async mode, no `mark_message_read`, and no domain-layer features were
added — deliberate decisions, recorded in the board history and
`tmp/clearkan-integration-reply.md`.

### Added
- **Thread-safety contract** (CKM-19), now documented and SemVer'd:
  Ctx/Graph/Auth are safe for concurrent use across threads. `Ctx.graph()`
  takes a lock around the miss path (two racing threads can no longer
  build two Graphs and orphan an httpx pool); `Graph.close()`,
  `Ctx.close()`, and the Ctx context-manager form provide clean shutdown;
  `Auth._lock()` adds an in-process `threading.Lock` and documents that
  flock-on-own-fd also serialises threads (load-bearing — do not
  "optimise" away). Offline: 20-thread race, close, and context-manager
  tests. Live-verified on one tenant (doctor, smoke, full live suite).
- **Blessed programmatic API** (CKM-20): `ckm365.tools.Ctx`, the tool
  functions in `ckm365.tools.{mail,calendar,watch,accounts}`, the models
  they return, and `Graph(transport=...)` are the supported non-MCP,
  non-agent surface, covered by SemVer from this tag. Documented in
  README + `docs/usage-modes.md` ("Programmatic use", with the correct
  `list_new_messages` dict return shape); guarded by an import-contract
  test. Live-verified: documented pattern (bootstrap poll, delta token
  round-trip, context-manager close) ran against a real tenant.
- **App-only prep** (CKM-5, not yet live-verified — the tenant work is
  interactive): `scripts/add-app-permissions.sh` (application role-type
  permissions, preserves existing delegated scopes, grant-verified
  against actual appRoleAssignments, `--dry-run`) and
  `docs/app-only-setup.md` (per-tenant runbook: RBAC-for-Applications
  scoping FIRST, certificate credential preferred, out-of-scope negative
  test mandatory). Records the union caveat: an Entra app-role consent is
  NOT narrowed by an Exchange management scope, so RBAC-only is the
  proposed primary path.

## [1.3.0] — 2026-07-30

### Added
- Live integration suite `tests/test_live.py` (CKM-9): env-gated
  (`CKM365_LIVE_ACCOUNT`), zero-residue — read path, the full
  createReply → PATCH-top → attach → update → delete cycle with a 404
  residue check, non-draft refusal, calendar cycle, delta bootstrap.
  Verified against both tenants. Companion
  `scripts/create-test-mailbox.ps1` / `remove-test-mailbox.ps1` provision
  `tst.*` shared mailboxes (remove refuses non-`tst.*` addresses).
- `AGENTS.md` — the session entry point for agents: reading order,
  working loop, public-repo rules, code map, and the Graph gotchas
  already paid for.

### Changed
- Simplification pass (CKM-14): shared `pull()` list-fetch helper;
  `create_draft` takes `body_html` like its siblings; `add_attachment`
  derives name/MIME from the file; model field-shape consistency.
  Deliberately kept (recorded on the board): literal tool signatures,
  the per-call `account` parameter, app-only auth code, explicit patch
  builders.

## [1.2.0] — 2026-07-30

Three features built by parallel review-hardened subagent worktrees,
merged and live-verified.

### Added
- **Event-driven mail triggers**: `list_new_messages` / `wait_for_message`
  read tools built on Graph delta queries (bootstrap windows the initial
  sync with `$filter=receivedDateTime ge now-60s` — Outlook delta ignores
  `$deltatoken=latest`, live-tested; token URLs rebuilt server-side so
  they can never redirect the bearer; runaway paging capped), client-side
  sender/subject filters, `get_watch_command`, and a `ckm365 watch` CLI
  that exits 0 on matching mail (run it as a harness background task to
  wake an agent) or 3 on timeout. Wake pattern live-verified end to end.
- **Admin CLI**: `ckm365 mailbox grant|revoke|create-test|remove-test`
  (prints the exact Exchange Online PowerShell, always print-only),
  `ckm365 app register|add-send-scopes|consent-status` (dry-run by
  default; `--run` double-confirms), and `ckm365 doctor` (local health
  checks: profiles, cache perms, logins, likely consent tier).
- **Per-profile send cap**: `allow_send = false` in profiles.toml blocks
  the send tier for that profile regardless of server flags AND keeps
  send scopes out of its token requests. New `docs/onboarding.md`
  quickstart for additional users joining in personal capacity.

## [1.1.0] — 2026-07-30

### Added
- `respond_event` — accept / tentatively accept / decline meeting
  invitations; notifying the organizer (`send_response=True`, the default)
  is send-tier, calendar-only updates are write-tier.
- `create_event(online_meeting=True)` provisions a Teams meeting via Graph
  (`join_url` on the returned event). Note: silently unavailable when the
  organizer mailbox has no Teams license (e.g. unlicensed shared
  mailboxes) — organize from a licensed account instead.

## [1.0.0] — 2026-07-30

Initial public release. Multi-tenant Microsoft Graph mail + calendar MCP
server, live-verified on two tenants (delegated device-code auth, shared
mailboxes, cross-tenant send).

### Added
- Named account profiles (`~/.config/ckm365/profiles.toml`), one per
  (tenant, app registration), tenant authority always pinned — the
  `common`/`organizations`/`consumers` aliases are rejected.
- Capability tiers: read-only by default; `--write` for draft-only mail
  writes, attachments, and calendar writes; `--write --enable-send` for
  `send_draft` and attendee-bearing event writes. Send scopes are consented
  per tenant as a deliberate opt-in (`scripts/add-send-scopes.sh`).
- 15 tools: mail (list/get/folders/attachments; reply/forward/new drafts,
  draft update, draft-only attach, gated send), calendar (calendarView
  list, get, gated create/update), and `list_accounts` (profile discovery
  with descriptions).
- Two front doors over the same typed functions: `ckm365 serve` (MCP/stdio)
  and `ckm365.agent_tools.register` (pydantic-ai, in-process).
- MSAL auth with per-profile serialized token cache: 0600 files, atomic
  writes, cross-process file locking, reload-before-access (survives
  refresh-token rotation across concurrent sessions), one identity per
  profile enforced.
- Graph client with tiered retry (429 any method honouring Retry-After;
  503/504 idempotent methods only), `@odata.nextLink` paging pinned to the
  Graph host, and typed error mapping.
- Interactive tenant setup scripts (app registration with grant-verified
  admin consent and ownership checks; send-scope opt-in) plus read-only
  and zero-residue write live-smoke scripts.
- Docs: usage modes (multi-tenant operator, personal single-account,
  planned app-only), Softeria reference study, module layout proposal.

### Security
- Draft-only invariant end to end: replies/forwards seeded via Graph
  `createReply`/`createReplyAll`/`createForward`; only `isDraft` messages
  are ever PATCHed or sent (with `If-Match`); delivered messages are never
  modified.
- Independent security + simplification reviews completed pre-release; all
  findings addressed or tracked on the in-repo board (`board/`). Hardening
  includes account-pin isolation (pinned servers drop the `account`
  parameter), `$search` escaping, timezone header validation, optional
  `CKM365_ATTACH_ROOT` attachment-path constraint, and audit logging of
  ids/counts only — never bodies, subjects, or tokens.
