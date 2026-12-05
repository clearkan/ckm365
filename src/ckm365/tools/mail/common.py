"""Plumbing every mail module shares: paths, headers, /$batch fan-out,
and the compose-region fence.

Nothing here is a tool. The batch helpers are the convention the triage
tools and get_message_headers are built on — one Graph call per message
id, 20 to a round trip, per-id outcomes, and one failure never stranding
the rest of the batch. The fence helpers are what let drafts.py rewrite
its own text without touching the quoted history, and verify.py find that
text again afterwards.
"""

import logging
import re

from ...graph import Graph, encode_segment as _seg, mailbox_path as _path

log = logging.getLogger("ckm365")


_MAX_BATCH_IDS = 200  # one triage call = at most 10 Graph batches
# [^<>] keeps a stray "<p " from scanning to the end of the input, and the
# lookahead stops an unclosed <p> from swallowing the next paragraph.
_PARAGRAPH_RE = re.compile(r"<p(\s[^<>]*)?>((?:(?!<p[\s>]).)*?)</p>",
                           re.IGNORECASE | re.DOTALL)


def style_paragraphs(html: str, font: str, size: str) -> str:
    """Style each paragraph: Outlook does not cascade a wrapper's style."""
    def styled(match: re.Match[str]) -> str:
        content = match.group(2)
        if not content.strip() or "font-family" in match.group(0).lower():
            return match.group(0)
        opening = match.string[match.start():match.start(2)]
        closing = match.string[match.end(2):match.end()]
        if match.group(1) is None:
            opening = opening[:-1] + ' style="margin:0 0 12pt 0">'
        return (opening + f'<span style="font-size:{size};font-family:{font}">'
                + content + "</span>" + closing)

    return _PARAGRAPH_RE.sub(styled, html)


# --- block spacing (Outlook's seeded stylesheet) ---------------------------
#
# A reply Graph seeds carries Outlook's head stylesheet,
# `<style>P {margin-top:0;margin-bottom:0;}</style>`, and our text is
# inserted into that same document, so the rule zeroes OUR paragraphs too:
# plain <p> from pandoc or an LLM ran together with no blank line between
# them (reported live, 2026-11-18). Outlook styles its own paragraphs
# inline, which is why the quoted history looked fine. Inline style beats
# the stylesheet and survives Exchange's store, so every block element we
# write carries its own margin unless the caller set one.

BLOCK_MARGIN = "margin:0 0 12pt 0"   # the same spacing style_paragraphs uses
_BLOCK_RE = re.compile(r"<(p|ul|ol|table|blockquote|h[1-6])(\s[^<>]*)?>", re.IGNORECASE)
_STYLE_ATTR = re.compile(r"""\bstyle\s*=\s*(["'])(.*?)\1""", re.IGNORECASE | re.DOTALL)
_ZEROING_RULE = re.compile(
    r"<style[^>]*>[^<]*?(?<![\w-])p\s*\{[^}]*margin(?:-top|-bottom)?\s*:\s*0", re.IGNORECASE)


def block_margins(html: str) -> str:
    """Give each block element without an inline margin BLOCK_MARGIN."""
    def spaced(match: re.Match[str]) -> str:
        tag, attrs = match.group(1), match.group(2) or ""
        style = _STYLE_ATTR.search(attrs)
        if style is None:
            return f'<{tag}{attrs} style="{BLOCK_MARGIN}">'
        if "margin" in style.group(2).lower():
            return match.group(0)
        value = style.group(2).strip()
        merged = f"{BLOCK_MARGIN};{value}" if value else BLOCK_MARGIN
        q = style.group(1)
        attrs = attrs[:style.start()] + f"style={q}{merged}{q}" + attrs[style.end():]
        return f"<{tag}{attrs}>"

    return _BLOCK_RE.sub(spaced, html or "")


def unspaced_blocks(content: str, written: str) -> int:
    """How many block elements in `written` the document's own stylesheet
    will squash: 0 unless `content` carries a p{margin:0} rule."""
    if not _ZEROING_RULE.search(content or ""):
        return 0
    return sum(1 for m in _BLOCK_RE.finditer(written or "")
               if m.group(1).lower() == "p"
               and not ((s := _STYLE_ATTR.search(m.group(2) or ""))
                        and "margin" in s.group(2).lower()))


def prefer(body_format: str) -> dict[str, str]:
    if body_format not in ("text", "html"):
        raise ValueError("body_format must be 'text' or 'html'")
    return {"Prefer": f'outlook.body-content-type="{body_format}"'}


def message_path(mailbox: str, message_id: str, suffix: str = "") -> str:
    return _path(mailbox, f"messages/{_seg(message_id, 'message_id')}{suffix}")


def require_draft(g: Graph, path: str, verb: str,
                  select: str = "id,isDraft",
                  headers: dict[str, str] | None = None) -> dict:
    """The draft-only invariant lives here: fetch and refuse non-drafts.

    Callers that go on to PATCH the message pass the wider `select` they
    need (and prefer("html") for a body), so the guard read doubles as the
    read-before-write and no second GET is needed.
    """
    current = g.get(path, params={"$select": select}, headers=headers)
    if not current.get("isDraft"):
        raise ValueError(f"refusing to {verb} a non-draft message")
    return current


# --- the compose region (CKM-42; marker rebuilt in CKM-48) -----------------
#
# A reply draft is three things stacked: OUR text, then (optionally) the
# profile signature, then the quoted history Graph seeded. Only the first
# is ours to rewrite, and HTML alone cannot tell the three apart — the
# 2026-08-18 scripts guessed the boundary from a literal phrase in the
# signature, which works exactly once. So whatever writes a draft body
# FENCES what it wrote, and revise_draft/verify_message read the fence back.
#
# The fence is a pair of EMPTY SENTINEL DIVS carrying an id. It was a pair
# of HTML COMMENTS until CKM-48, and that is why the compose loop never
# once worked live: EXCHANGE STRIPS EVERY COMMENT INSIDE <body> when it
# stores a body, so the fence was always gone by the time anything read it
# back — revise_draft then prepended instead of replacing, silently, on
# every draft ckm365 had ever made, and verify_message always reported
# boundary "quote". Measured 2026-09-15 on both tenants, PATCH then GET:
# an HTML comment and a conditional comment both vanish; an id, a class and
# a data- attribute on a real element all survive verbatim. Empty divs are
# what Graph itself uses to mark up a reply body (`<div id="appendonsend">`,
# `<div id="divRplyFwdMsg">`), so Outlook is known to render them as
# nothing. Caller HTML carrying one of our ids is refused.
# Quoted history is sender-controlled, so a fence below the quote is not ours.

BODY_MARK = "ckm365-body"
SIGNATURE_MARK = "ckm365-signature"

# What a mail client leaves behind where the quoted history begins. Outlook
# and Graph's createReply produce the first two; the rest cover mail that
# came back through another client.
# `class="plaintext"` is there because Graph seeds a reply to a PLAIN-TEXT
# original completely differently: no divRplyFwdMsg, no <hr>, no blockquote,
# just the quoted text wrapped in <div class="PlainText"> with <br> breaks.
# Without it, quoted_thread reads False on a draft whose quote is perfectly
# intact — a false negative on a pre-send check, found live on 2026-09-15
# while verifying CKM-48 (one tenant's newest mail was HTML, the other's
# plain text, and only the second failed).
QUOTE_MARKS = ("divrplyfwdmsg", 'id="appendonsend"', "gmail_quote",
               "-----original message-----", "<blockquote",
               'class="plaintext"')


# The subset GRAPH writes at the top of a quote it seeds (createReply,
# createForward, and our own MIME persona reply). Only these bound a fence:
# everything a sender wrote sits below them, and our own text may well hold
# a <blockquote> or an "Original Message" line, which must not cut our fence
# short. Caller HTML carrying one is refused (`unfenced`).
SEED_MARKS = ("divrplyfwdmsg", 'id="appendonsend"', 'class="plaintext"')


def quote_limit(content: str) -> int:
    """Where Graph's seeded quote starts, or the body's end without one."""
    lowered = content.lower()
    return min((at for mark in SEED_MARKS
                if (at := lowered.find(mark)) >= 0), default=len(content))


def fence_open(mark: str) -> str:
    return f'<div id="{mark}-start"></div>'


def fence_close(mark: str) -> str:
    return f'<div id="{mark}-end"></div>'


def fence(mark: str, html: str) -> str:
    return fence_open(mark) + html + fence_close(mark)


def fenced_region(content: str, mark: str) -> tuple[int, int] | None:
    """(start, end) inside a fence above the quote, or None when unfenced."""
    content = content or ""
    limit = quote_limit(content)
    opener, closer = fence_open(mark), fence_close(mark)
    start = content.find(opener, 0, limit)
    if start < 0:
        return None
    end = content.find(closer, start + len(opener), limit)
    return None if end < 0 else (start + len(opener), end)


# Any spelling of an id attribute naming one of ours: case, spaces and
# quotes vary, and a lenient parser reads them all the same.
_OUR_ID_RE = re.compile(r"""\bid\s*=\s*["']?\s*ckm365-""", re.IGNORECASE)


def unfenced(html: str | None, name: str, *, quote_marks: bool = True) -> str:
    """Refuse caller HTML that carries our own markers (and, unless
    quote_marks=False, the markers Graph seeds at the top of a quote)."""
    value = html or ""
    if _OUR_ID_RE.search(value):
        raise ValueError(
            f"{name} must not contain ckm365's compose markers "
            '(id="ckm365-..."): they fence the region revise_draft '
            "rewrites, and a forged one would make that region ambiguous")
    lowered = value.lower().replace("'", '"')
    if quote_marks and any(mark in lowered for mark in SEED_MARKS):
        raise ValueError(
            f"{name} must not contain the markers Graph puts at the top of "
            "a quoted reply (divRplyFwdMsg, appendonsend, "
            'class="PlainText"): ckm365 reads them as where your text ends')
    return value


def batch_ids(message_ids: list[str]) -> list[str]:
    """Validate and de-duplicate the id list every triage tool takes.

    Duplicates collapse (patching one message twice in a batch is
    pointless), so "ok" counts DISTINCT messages and may be lower than the
    number of ids passed in.
    """
    if isinstance(message_ids, str):  # a bare id is the obvious LLM mistake,
        raise ValueError(            # and would otherwise batch its letters
            "message_ids must be a LIST of message ids, not a single string")
    ids = list(dict.fromkeys((m or "").strip() for m in message_ids or []))
    if not ids:
        raise ValueError("message_ids is empty")
    if len(ids) > _MAX_BATCH_IDS:
        raise ValueError(f"at most {_MAX_BATCH_IDS} message ids per call, got "
                         f"{len(ids)} — split it into several calls")
    for message_id in ids:
        _seg(message_id, "message_id")  # reject junk before any Graph call
    return ids


def batch_error(result: dict) -> str:
    err = (result.get("body") or {}).get("error") or {}
    detail = f"{err.get('code') or ''} {err.get('message') or ''}".strip()
    return f"{result['status']} {detail}".strip()[:200]


def apply_each(g: Graph, mb: str, ids: list[str], method: str,
               suffix: str = "", body: dict | None = None
               ) -> tuple[list[tuple[str, dict]], list[dict]]:
    """Run one Graph call per message id through /$batch; split the outcome
    into (succeeded [(id, response body)], failed [{"id", "error"}])."""
    results = g.batch([{"method": method, "url": message_path(mb, i, suffix),
                        **({"body": body} if body is not None else {})}
                       for i in ids])
    ok: list[tuple[str, dict]] = []
    failed: list[dict] = []
    for message_id, result in zip(ids, results):
        if 200 <= result["status"] < 300:
            ok.append((message_id, result["body"] or {}))
        else:
            failed.append({"id": message_id, "error": batch_error(result)})
    return ok, failed


def outcome(tool: str, mb: str, ok: list, failed: list, **extra) -> dict:
    log.info("tool=%s mailbox=%r ok=%d failed=%d", tool, mb, len(ok), len(failed))
    return {"ok": len(ok), "failed": failed, **extra}
