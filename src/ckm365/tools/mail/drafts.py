"""Draft writes and the one send.

Replies/forwards are ALWAYS seeded via Graph createReply/createReplyAll/
createForward so Graph assembles the quoted history and threading
headers; our content is then PATCHed into the top of the returned draft
(with If-Match). Delivered messages are never modified here, and only
send_draft sends — behind the send tier.

What we PATCH in is FENCED (common.BODY_MARK / SIGNATURE_MARK) so the
text we wrote can be found again: revise_draft rewrites what is inside
the body fence and leaves the signature and the quoted history exactly
where Graph put them. The profile's signature_html rides along at
creation, so it stops being a literal pasted into a script (CKM-42).
The fence is a pair of empty sentinel DIVS; it was HTML comments until
CKM-48 found that Exchange strips those on store, which had silently
broken every revision ckm365 ever made — see common.py.
create_reply_draft, create_forward_draft, create_draft, revise_draft and
create_persona_reply give every block element of caller text an inline
margin (common.block_margins), because the stylesheet Graph seeds into a
reply zeroes paragraph margins. The profile's compose_font, when set, is
then applied per paragraph to the same text.
"""

import base64
import html as _html
import logging
import re
from email.message import EmailMessage
from email.utils import formatdate, getaddresses

from ...graph import Graph, mailbox_path, mailbox_path as _path
from ...models import Draft
from ..context import Ctx
from .common import (BODY_MARK, SIGNATURE_MARK, block_margins, fence,
                     fenced_region, message_path, prefer, require_draft,
                     style_paragraphs, unfenced)
from .exclusions import draft_warnings, for_profile

log = logging.getLogger("ckm365")


_BODY_TAG = re.compile(r"<body[^>]*>", re.IGNORECASE)


def _addrs(addresses: list[str]) -> list[dict]:
    return [{"emailAddress": {"address": a}} for a in addresses]


def _prepend(content: str, new_html: str) -> str:
    """Insert new_html at the top of a draft body Graph assembled for us —
    inside <body> when there is one, so the quoted history that follows is
    untouched."""
    m = _BODY_TAG.search(content or "")
    i = m.end() if m else 0
    return content[:i] + new_html + content[i:]


def _body(content: str) -> dict:
    return {"contentType": "html", "content": content}


def _composed(body_html: str, signature_html: str | None) -> str:
    """Our half of a draft body: the text, then the signature, each fenced.

    Fencing the signature separately is what lets revise_draft replace the
    text above it without the caller re-supplying it (the 2026-08-18
    scripts had to splice it back by hand, twice).
    """
    return fence(BODY_MARK, unfenced(body_html, "body_html")) + (
        fence(SIGNATURE_MARK, signature_html) if signature_html else "")


def _signature(ctx: Ctx, account: str | None, wanted: bool) -> str | None:
    """The profile's signature_html, unless this call opted out of it."""
    return ctx.profile(account).signature_html if wanted else None


def _styled(ctx: Ctx, account: str | None, html: str) -> str:
    """Caller text as it goes into a draft: every block element spaced
    inline (the seeded stylesheet zeroes <p> margins; see common.py), then
    the profile's compose_font when it has one."""
    html = block_margins(html)
    p = ctx.profile(account)
    return (style_paragraphs(html, p.compose_font, p.compose_size)
            if p.compose_font else html)


def _etag_header(data: dict) -> dict[str, str] | None:
    """If-Match narrows the isDraft check-then-act window: an intervening
    change 412s instead of patching a message that is no longer a draft."""
    etag = data.get("@odata.etag")
    return {"If-Match": etag} if etag else None


def _insert_top(g: Graph, mb: str, draft_id: str, body_html: str,
                signature_html: str | None = None) -> Draft:
    path = message_path(mb, draft_id)
    data = g.get(path, params={"$select": Draft.SELECT}, headers=prefer("html"))
    current = Draft.from_graph(data)
    composed = _composed(body_html, signature_html)
    content = _prepend(current.body.content if current.body else "", composed)
    patched = g.patch(path, json={"body": _body(content)},
                      params={"$select": Draft.SELECT},
                      headers=_etag_header(data))
    return Draft.from_graph(patched)


def create_reply_draft(ctx: Ctx, message_id: str, body_html: str = "", *,
                       reply_all: bool = False, signature: bool = True,
                       account: str | None = None,
                       mailbox: str | None = None) -> Draft:
    """Create a reply (or reply-all) draft seeded by Graph with the quoted
    history and threading headers, inserting body_html at the top. Never sends.

    reply_all is decided HERE and cannot be changed later — Graph fixes the
    recipients when it seeds the draft. To switch, discard_draft this one
    and create another (that is what the choice costs; the alternative,
    patching recipients onto a reply, silently loses the ones Graph
    derived).

    The profile's signature_html (profiles.toml) is appended below your
    text unless signature=False. Both regions are FENCED, so revise_draft
    can rewrite your text later without disturbing the signature or the
    quoted history.

    THE MESSAGE MUST LIVE IN THE MAILBOX YOU ARE REPLYING FROM. Graph
    seeds the reply from its own copy, so a shared mailbox cannot reply to
    something delivered to a person's mailbox — the usual agent-persona
    case. Copying the original in does not rescue it: a MIME import
    arrives isDraft=true and createReply then fails 400
    ErrorInvalidReferenceItem. Compose the reply as MIME instead
    (docs/graph-direct.md).

    Returns the Draft; keep its id for update_draft / revise_draft /
    add_attachment / verify_message / send_draft.
    The result carries recipient_warnings when the profile has an exclusion list.
    """
    ctx.require_write()
    entries = for_profile(ctx, account)
    body_html = _styled(ctx, account, unfenced(body_html, "body_html"))
    signature_html = _signature(ctx, account, signature)
    g, mb = ctx.target(account, mailbox)
    action = "createReplyAll" if reply_all else "createReply"
    created = g.post(message_path(mb, message_id, f"/{action}")) or {}
    draft = _insert_top(g, mb, created["id"], body_html, signature_html)
    draft.recipient_warnings = draft_warnings(entries, draft)
    return draft


def create_forward_draft(ctx: Ctx, message_id: str, to: list[str],
                         body_html: str = "", *, signature: bool = True,
                         account: str | None = None,
                         mailbox: str | None = None) -> Draft:
    """Create a forward draft with the quoted original; recipients are set in
    the createForward call itself (never patched later). Never sends.

    The profile's signature_html is appended below your text unless
    signature=False, and both regions are fenced for revise_draft.
    The result carries recipient_warnings when the profile has an exclusion list.
    """
    ctx.require_write()
    entries = for_profile(ctx, account)
    body_html = _styled(ctx, account, unfenced(body_html, "body_html"))
    signature_html = _signature(ctx, account, signature)
    g, mb = ctx.target(account, mailbox)
    created = g.post(message_path(mb, message_id, "/createForward"),
                     json={"toRecipients": _addrs(to)}) or {}
    draft = _insert_top(g, mb, created["id"], body_html, signature_html)
    draft.recipient_warnings = draft_warnings(entries, draft)
    return draft


def update_draft(ctx: Ctx, message_id: str, *, subject: str | None = None,
                 body_html: str | None = None, to: list[str] | None = None,
                 cc: list[str] | None = None, bcc: list[str] | None = None,
                 account: str | None = None,
                 mailbox: str | None = None) -> Draft:
    """Update SUBJECT and RECIPIENTS on an existing draft (and, bluntly, the
    body). Refuses to touch non-draft messages.

    body_html here REPLACES the whole body — on a reply that throws away
    the quoted history Graph assembled and the signature with it. To
    rewrite what you wrote and keep both, use revise_draft. This tool
    stays the right one for subject/to/cc/bcc, and for deliberately
    flattening a body to exactly what you pass.
    The result carries recipient_warnings when the profile has an exclusion list.
    """
    ctx.require_write()
    entries = for_profile(ctx, account)
    g, mb = ctx.target(account, mailbox)
    path = message_path(mb, message_id)
    current = require_draft(g, path, "modify")
    patch: dict = {}
    if subject is not None:
        patch["subject"] = subject
    if body_html is not None:
        # Our fence ids are refused so a flattened body cannot carry a
        # forged fence for revise_draft; a pasted quote stays allowed.
        patch["body"] = _body(unfenced(body_html, "body_html", quote_marks=False))
    for key, value in (("toRecipients", to), ("ccRecipients", cc),
                       ("bccRecipients", bcc)):
        if value is not None:
            patch[key] = _addrs(value)
    if not patch:
        raise ValueError("nothing to update")
    draft = Draft.from_graph(
        g.patch(path, json=patch, params={"$select": Draft.SELECT},
                headers=_etag_header(current)))
    draft.recipient_warnings = draft_warnings(entries, draft)
    return draft


def revise_draft(ctx: Ctx, message_id: str, body_html: str, *,
                 insert_if_unfenced: bool = False,
                 account: str | None = None,
                 mailbox: str | None = None) -> Draft:
    """Rewrite the text YOU wrote in a draft, keeping the quoted history and
    the signature exactly as they are. This is the tool for a second draft.

    update_draft(body_html=...) REPLACES the entire body, which on a reply
    throws away the quoted thread Graph assembled and any signature with
    it. This one replaces only the fenced region that create_reply_draft /
    create_forward_draft / create_draft wrote, so revising a reply four
    times costs four calls and loses nothing.

    Send the WHOLE new text each time — body_html is the region's new
    contents, not an addition to it. Subject and recipients are not touched
    here; that is update_draft's job. Refuses non-draft messages.

    On a draft with no fence this REFUSES rather than guessing, because
    guessing is what CKM-48 was: the fallback used to insert at the top,
    which on a draft that already held a version of the message left TWO
    complete versions stacked in a client-facing draft, the stale one still
    naming the wrong attachment. If it returns, it replaced.

    Pass insert_if_unfenced=True for a draft ckm365 did not compose — one
    written in Outlook, or created before v2.7.0 — where inserting at the
    top and fencing it is the sensible thing. Re-read it afterwards: that
    call ADDS. If instead the draft is ckm365's own and simply wrong, the
    cheap fix is discard_draft then create_reply_draft again; to replace
    the whole body including the quote, that is update_draft.
    """
    ctx.require_write()
    new_html = _styled(ctx, account, unfenced(body_html, "body_html"))
    g, mb = ctx.target(account, mailbox)
    path = message_path(mb, message_id)
    data = require_draft(g, path, "revise", select=Draft.SELECT,
                         headers=prefer("html"))
    current = Draft.from_graph(data)
    content = current.body.content if current.body else ""
    region = fenced_region(content, BODY_MARK)
    if region:
        start, end = region
        merged = content[:start] + new_html + content[end:]
    elif insert_if_unfenced:
        merged = _prepend(content, fence(BODY_MARK, new_html))
    else:
        raise ValueError(
            "this draft carries no ckm365 compose fence, so there is no "
            "region to replace and revising it would ADD a second copy of "
            "the message rather than update it. Pass "
            "insert_if_unfenced=True to insert at the top and fence it "
            "(right for a draft composed in Outlook), or discard_draft and "
            "create the reply again, or use update_draft to replace the "
            "whole body including the quoted history.")
    patched = g.patch(path, json={"body": _body(merged)},
                      params={"$select": Draft.SELECT},
                      headers=_etag_header(data))
    log.info("tool=revise_draft mailbox=%r message_id=%r fenced=%s bytes=%d",
             mb, message_id, bool(region), len(merged))
    return Draft.from_graph(patched)



# --- the persona reply (CKM-45) --------------------------------------------
#
# An agent persona is a SHARED MAILBOX, and Graph gives it no way to answer
# a thread through JSON. Two walls, both verified: a draft created in the
# shared mailbox has from/sender set to the SIGNED-IN USER, so the mail goes
# out under a person's name; and In-Reply-To/References cannot be PATCHed at
# all (400 InvalidInternetMessageHeader, x- prefixes only), so threading
# cannot be added after creation. createReply is no escape either, because it
# only works on a message living in the mailbox being replied FROM — and the
# counterparty wrote to the human, not to the persona.
#
# MIME import is the one route through, and it clears both walls at once:
# Graph PRESERVES From, Message-ID, In-Reply-To and References verbatim when
# a message arrives as RFC-5322. Proven end to end in the wild on 2026-08-30,
# including through a real send.

_RE_PREFIX = re.compile(r"^\s*re\s*:", re.IGNORECASE)


def _quoted_history(original: dict) -> str:
    """Outlook's own "On <date>, <who> wrote:" block over the original body.

    Graph seeds this for us on a createReply; a MIME import has no seed, so
    we build it. Kept crude on purpose — it is quoted history, not content.
    """
    sender = (original.get("from") or {}).get("emailAddress") or {}
    who = sender.get("name") or sender.get("address") or "the sender"
    when = original.get("receivedDateTime") or ""
    body = (original.get("body") or {}).get("content") or ""
    return (f'<div id="divRplyFwdMsg"><hr>'
            f"<b>From:</b> {_html.escape(str(who))}<br>"
            f"<b>Sent:</b> {_html.escape(str(when))}<br>"
            f"<b>Subject:</b> {_html.escape(str(original.get('subject') or ''))}"
            f"</div>{body}")


def _reply_recipients(original: dict, persona: str, reply_all: bool
                      ) -> tuple[list[str], list[str]]:
    """Who a reply goes to: the sender, plus everyone else if reply_all.

    The persona itself is dropped from both lists — replying to a thread it
    is on must not mail itself — and so is any duplicate.
    """
    def addrs(key: str) -> list[str]:
        return [(r.get("emailAddress") or {}).get("address") or ""
                for r in original.get(key) or []]

    sender = ((original.get("from") or {}).get("emailAddress") or {}).get("address")
    to = [sender] if sender else []
    cc: list[str] = []
    if reply_all:
        to += addrs("toRecipients")
        cc = addrs("ccRecipients")
    seen = {persona.lower()}
    def dedupe(items: list[str]) -> list[str]:
        out = []
        for a in items:
            low = (a or "").lower()
            if low and low not in seen:
                seen.add(low)
                out.append(a)
        return out
    return dedupe(to), dedupe(cc)


def create_persona_reply(ctx: Ctx, message_id: str, *, as_mailbox: str,
                         body_html: str, reply_all: bool = False,
                         signature: bool = True, account: str | None = None,
                         mailbox: str | None = None) -> Draft:
    """Reply to a message AS a shared mailbox, correctly threaded, when the
    original was delivered somewhere else.

    This is the agent-persona case and the ONLY tool that handles it.
    create_reply_draft cannot: Graph seeds a reply from its own copy of the
    message, so a shared mailbox can only reply to something already in that
    shared mailbox, and counterparties write to the human. create_draft with
    an "RE:" subject loses In-Reply-To/References, so the reply starts a new
    conversation in the counterparty's client, and those headers CANNOT be
    PATCHed on afterwards (Graph refuses any header not starting with x-).

    So this builds the reply as MIME and imports it, which is the one route
    that keeps BOTH the authorship and the threading. The draft lands in
    `as_mailbox`'s own Drafts, From set to `as_mailbox`, In-Reply-To and
    References pointing at the counterparty's real Message-ID, with the
    quoted history inline and your text fenced for revise_draft.

    `message_id` is the original, read from `mailbox` (the human's, by
    default the signed-in user). `as_mailbox` is the persona replying — you
    need Send As on it for the eventual send, which is NOT checked here
    because nothing is sent here.

    Still draft-only: a human reviews and sends, as with every other tool.
    The result carries recipient_warnings when the profile has an exclusion list.
    """
    ctx.require_write()
    entries = for_profile(ctx, account)
    new_html = _styled(ctx, account, unfenced(body_html, "body_html"))
    g, mb = ctx.target(account, mailbox)
    original = g.get(message_path(mb, message_id), params={"$select": (
        "subject,from,toRecipients,ccRecipients,receivedDateTime,"
        "internetMessageId,internetMessageHeaders,body")},
        headers=prefer("html"))

    parent_id = original.get("internetMessageId") or ""
    references = ""
    for header in original.get("internetMessageHeaders") or []:
        if (header.get("name") or "").lower() == "references":
            references = header.get("value") or ""
    subject = original.get("subject") or ""
    if not _RE_PREFIX.match(subject):
        subject = f"RE: {subject}"
    to, cc = _reply_recipients(original, as_mailbox, reply_all)
    if not to:
        raise ValueError("the original message has no sender to reply to")

    signature_html = _signature(ctx, account, signature)
    composed = _composed(new_html, signature_html) + _quoted_history(original)

    message = EmailMessage()
    message["From"] = as_mailbox
    message["To"] = ", ".join(to)
    if cc:
        message["Cc"] = ", ".join(cc)
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    if parent_id:
        message["In-Reply-To"] = parent_id
        message["References"] = f"{references} {parent_id}".strip()
    # BASE64, never quoted-printable: EmailMessage defaults to QP and its
    # soft line breaks come back through Exchange mangled, silently eating a
    # character mid-word ("set the brief" -> "set =he brief"). Invisible in a
    # draft listing; it only shows on reading the stored body back.
    message.set_content("This message requires an HTML-capable reader.",
                        cte="base64")
    message.add_alternative(composed, subtype="html", charset="utf-8",
                            cte="base64")

    created = g.post(
        mailbox_path(as_mailbox, "mailFolders/drafts/messages"),
        content=base64.b64encode(message.as_bytes()),
        headers={"Content-Type": "text/plain"})
    log.info("tool=create_persona_reply as_mailbox=%r message_id=%r "
             "reply_all=%s threaded=%s", as_mailbox, message_id, reply_all,
             bool(parent_id))
    draft = Draft.from_graph(created)
    draft.recipient_warnings = draft_warnings(entries, draft)
    return draft


def discard_draft(ctx: Ctx, message_id: str, *, account: str | None = None,
                  mailbox: str | None = None) -> dict:
    """Throw away a DRAFT you no longer want — the inverse of create_*_draft.

    Refuses anything that is not a draft, so this can never touch delivered
    mail (that is move_message's territory, and it does not delete either).
    Graph moves a deleted message to Deleted Items rather than purging it,
    so a discard is recoverable from the mailbox — but the draft's id dies
    with the move, and any attachment ids on it with it.

    Use it when a draft is wrong beyond revising: the common case is
    switching a reply to a reply-all, which Graph fixes at creation
    (discard, then create_reply_draft(reply_all=True)).

    Returns {"discarded": true, "message_id"}.
    """
    ctx.require_write()
    g, mb = ctx.target(account, mailbox)
    path = message_path(mb, message_id)
    require_draft(g, path, "discard")
    g.request("DELETE", path)
    log.info("tool=discard_draft mailbox=%r message_id=%r", mb, message_id)
    return {"discarded": True, "message_id": message_id}


def create_draft(ctx: Ctx, *, to: list[str], subject: str, body_html: str,
                 cc: list[str] | None = None, bcc: list[str] | None = None,
                 signature: bool = True, account: str | None = None,
                 mailbox: str | None = None) -> Draft:
    """Create a brand-new draft (not a reply or forward). Never sends.

    The profile's signature_html is appended below body_html unless
    signature=False, and both regions are fenced so revise_draft can
    rewrite the text without touching the signature. For a REPLY use
    create_reply_draft — only Graph can assemble the quoted history and
    the threading headers that keep it in the thread.

    SENDING AS A SHARED MAILBOX (agent persona, ops@, ...): passing
    mailbox= puts the draft in that mailbox but does NOT make it the
    author. Graph sets from/sender to the SIGNED-IN USER, so the mail goes
    out under their name — silently, because the draft listing shows the
    mailbox you asked for. There is no from= parameter yet (CKM-45).
    Until there is: PATCH `from` on the returned draft, then confirm with
    `$select=from,sender`. For a persona reply that must also THREAD, see
    the MIME-import recipe in docs/graph-direct.md — Graph will not accept
    In-Reply-To any other way.
    The result carries recipient_warnings when the profile has an exclusion list.
    """
    ctx.require_write()
    entries = for_profile(ctx, account)
    body_html = _styled(ctx, account, unfenced(body_html, "body_html"))
    signature_html = _signature(ctx, account, signature)
    g, mb = ctx.target(account, mailbox)
    message: dict = {
        "subject": subject,
        "body": _body(_composed(body_html, signature_html)),
        "toRecipients": _addrs(to),
    }
    if cc:
        message["ccRecipients"] = _addrs(cc)
    if bcc:
        message["bccRecipients"] = _addrs(bcc)
    created = g.post(_path(mb, "messages"), json=message)
    draft = Draft.from_graph(created)
    draft.recipient_warnings = draft_warnings(entries, draft)
    return draft


def send_draft(ctx: Ctx, message_id: str, *, account: str | None = None,
               mailbox: str | None = None, override_exclusions: bool = False) -> dict:
    """Send an existing draft. Refuses non-drafts and drafts with no
    recipients. Requires the server to run with --write AND --enable-send;
    the profile needs Mail.Send consent (ckm365 login <profile> --send)
    and must not set allow_send = false.
    Refuses exclusion-list matches unless override_exclusions=True and
    the operator has set allow_exclusion_override = true in profiles.toml.
    The override is the operator's decision; agents cannot enable it.
    """
    ctx.require_send(account)
    entries = for_profile(ctx, account)
    g, mb = ctx.target(account, mailbox)
    path = message_path(mb, message_id)
    current = require_draft(g, path, "send",
                            select="id,isDraft,subject,toRecipients,ccRecipients,bccRecipients")
    recipients = (len(current.get("toRecipients") or [])
                  + len(current.get("ccRecipients") or [])
                  + len(current.get("bccRecipients") or []))
    if not recipients:
        raise ValueError("refusing to send: draft has no recipients")
    warnings = draft_warnings(entries, Draft.from_graph(current))
    excluded = [w.address for w in warnings if w.action == "exclude"]
    if excluded and not override_exclusions:
        raise ValueError("send refused because of the exclusion list: " + ", ".join(excluded))
    if excluded:
        if not ctx.profile(account).allow_exclusion_override:
            raise ValueError(
                "send refused: allow_exclusion_override must be true in profiles.toml "
                "to override the exclusion list: " + ", ".join(excluded)
            )
        log.warning("tool=send_draft OVERRIDE mailbox=%r message_id=%r overridden=%d",
                    mb, message_id, len(excluded))
    g.post(path + "/send")
    log.info("tool=send_draft SENT mailbox=%r message_id=%r recipients=%d "
             "recipient_warnings=%d overridden=%d", mb, message_id, recipients,
             len(warnings), len(excluded))
    return {"sent": True, "message_id": message_id, "recipients": recipients,
            "recipient_warnings": warnings}
