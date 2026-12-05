"""Calendar tools over /calendarView and /events. Writes gated by Ctx."""

import re

from ..graph import encode_segment as _seg, mailbox_path as _path
from ..models import Event, EventSummary
from .context import Ctx, pull
from .mail.exclusions import check as _check, for_profile as _exclusions


def _refuse_excluded(ctx: Ctx, account: str | None, addresses: list[str],
                     subject: str | None, what: str) -> None:
    """An invitation or a response is outbound mail, so the exclusion list
    applies as it does to send_draft. There is no override here: to invite
    someone on the list, change the list."""
    entries = _exclusions(ctx, account)
    if not entries or not addresses:
        return
    excluded = [w.address for w in _check(entries, [(a, "") for a in addresses], subject)
                if w.action == "exclude"]
    if excluded:
        raise ValueError(f"{what} refused because of the exclusion list: "
                         + ", ".join(dict.fromkeys(excluded)))

_TZ_RE = re.compile(r"[A-Za-z0-9_+/ -]{1,64}")


def _tz_header(timezone: str | None) -> dict[str, str] | None:
    if timezone is None:
        return None
    if not _TZ_RE.fullmatch(timezone):  # keep it out of the Prefer header
        raise ValueError("invalid timezone name")
    return {"Prefer": f'outlook.timezone="{timezone}"'}


def _when(value: str, timezone: str) -> dict[str, str]:
    return {"dateTime": value, "timeZone": timezone}


def _attendees(addresses: list[str]) -> list[dict]:
    return [{"emailAddress": {"address": a}, "type": "required"} for a in addresses]


def list_events(ctx: Ctx, *, start: str, end: str, timezone: str | None = None,
                top: int = 50, account: str | None = None,
                mailbox: str | None = None) -> list[EventSummary]:
    """List calendar events between start and end (ISO 8601 datetimes, e.g.
    '2026-07-30T00:00:00'). Recurring events are expanded into instances.
    timezone (IANA name) controls the returned times' zone."""
    if not 1 <= top <= 500:
        raise ValueError("top must be between 1 and 500")
    headers = _tz_header(timezone)
    g, mb = ctx.target(account, mailbox)
    params = {"startDateTime": start, "endDateTime": end,
              "$select": EventSummary.SELECT, "$orderby": "start/dateTime",
              "$top": str(min(top, 100))}
    return pull(g, EventSummary, _path(mb, "calendarView"), params=params,
                top=top, headers=headers)


def get_event(ctx: Ctx, event_id: str, *, timezone: str | None = None,
              account: str | None = None, mailbox: str | None = None) -> Event:
    """Fetch one calendar event including attendees and body."""
    headers = _tz_header(timezone)
    g, mb = ctx.target(account, mailbox)
    data = g.get(_path(mb, f"events/{_seg(event_id, 'event_id')}"),
                 params={"$select": Event.SELECT}, headers=headers)
    return Event.from_graph(data)


def create_event(ctx: Ctx, *, subject: str, start: str, end: str,
                 timezone: str = "UTC", attendees: list[str] | None = None,
                 body_html: str | None = None, location: str | None = None,
                 online_meeting: bool = False, account: str | None = None,
                 mailbox: str | None = None) -> Event:
    """Create a calendar event. start/end are ISO 8601 datetimes interpreted
    in `timezone`. Attendees (email addresses) receive invitations the moment
    Graph saves the event, so attendee-bearing creates are send-tier and
    additionally require --enable-send. online_meeting=True asks Graph to
    provision a Teams meeting (join link in join_url; the organizer mailbox
    must be Teams-enabled). An attendee on the profile's exclusion list
    (action "exclude") refuses the create; there is no override."""
    ctx.require_write()
    if attendees:
        ctx.require_send(account)  # invitations are outbound mail (security review)
        _refuse_excluded(ctx, account, attendees, subject, "invitation")
    g, mb = ctx.target(account, mailbox)
    payload: dict = {"subject": subject, "start": _when(start, timezone),
                     "end": _when(end, timezone)}
    if attendees:
        payload["attendees"] = _attendees(attendees)
    if body_html is not None:
        payload["body"] = {"contentType": "html", "content": body_html}
    if location:
        payload["location"] = {"displayName": location}
    if online_meeting:
        payload["isOnlineMeeting"] = True
        payload["onlineMeetingProvider"] = "teamsForBusiness"
    created = g.post(_path(mb, "events"), json=payload)
    return Event.from_graph(created)


_RESPONSES = {"accept": "accept", "tentative": "tentativelyAccept",
              "decline": "decline"}


def respond_event(ctx: Ctx, event_id: str, response: str, *,
                  comment: str | None = None, send_response: bool = True,
                  account: str | None = None,
                  mailbox: str | None = None) -> dict:
    """Respond to a meeting invitation: response is 'accept', 'tentative',
    or 'decline'. send_response=True notifies the organizer (requires
    --enable-send); send_response=False only updates this calendar. A sent
    response to an organiser on the exclusion list is refused."""
    if response not in _RESPONSES:
        raise ValueError(f"response must be one of {sorted(_RESPONSES)}")
    ctx.require_write()
    if send_response:
        ctx.require_send(account)  # the response is outbound mail to the organizer
    g, mb = ctx.target(account, mailbox)
    if send_response and _exclusions(ctx, account):
        event = g.get(_path(mb, f"events/{_seg(event_id, 'event_id')}"),
                      params={"$select": "id,subject,organizer"})
        organizer = ((event.get("organizer") or {}).get("emailAddress") or {}
                     ).get("address")
        _refuse_excluded(ctx, account, [organizer] if organizer else [],
                         event.get("subject"), "response")
    payload: dict = {"sendResponse": send_response}
    if comment:
        payload["comment"] = comment
    g.post(_path(mb, f"events/{_seg(event_id, 'event_id')}/{_RESPONSES[response]}"),
           json=payload)
    return {"responded": response, "event_id": event_id,
            "response_sent": send_response}


def update_event(ctx: Ctx, event_id: str, *, subject: str | None = None,
                 start: str | None = None, end: str | None = None,
                 timezone: str = "UTC", location: str | None = None,
                 body_html: str | None = None, account: str | None = None,
                 mailbox: str | None = None) -> Event:
    """Update fields on an existing event (organizer copy). Updating an
    event that has attendees re-notifies them, so that case is send-tier
    and additionally requires --enable-send, and is refused when an
    attendee is on the exclusion list."""
    ctx.require_write()
    g, mb = ctx.target(account, mailbox)
    path = _path(mb, f"events/{_seg(event_id, 'event_id')}")
    current = g.get(path, params={"$select": "id,subject,attendees"})
    if current.get("attendees"):
        ctx.require_send(account)  # updates re-notify attendees (security review)
        attendees = [((a.get("emailAddress") or {}).get("address") or "")
                     for a in current["attendees"]]
        # a subject-scoped entry must not be dodged by renaming the event
        for scope_subject in {current.get("subject"), subject} - {None}:
            _refuse_excluded(ctx, account, attendees, scope_subject, "update")
    patch: dict = {}
    if subject is not None:
        patch["subject"] = subject
    if start is not None:
        patch["start"] = _when(start, timezone)
    if end is not None:
        patch["end"] = _when(end, timezone)
    if location is not None:
        patch["location"] = {"displayName": location}
    if body_html is not None:
        patch["body"] = {"contentType": "html", "content": body_html}
    if not patch:
        raise ValueError("nothing to update")
    updated = g.patch(path, json=patch)
    return Event.from_graph(updated)
