"""The six LOW findings from the 7 Nov security review (CKM-nwmdn9).

1. create_event / update_event / respond_event skipped the exclusion
   list, though invitations and responses are outbound mail.
2. update_draft let caller HTML carry ckm365's fence ids, so a flattened
   body could hold a forged fence for revise_draft to write into.
3. export_message logged the matched record's file name, which holds a
   subject slug (the logging rule is ids and counts only).
4. write_atomic wrote to `<name>.part`, clobbering (and on failure
   deleting) any existing file of that name.
5. check_recipients(exclusions_file=) read any path, so an agent could
   probe the disk.
6. tenant_id was checked only against the `common` aliases, but it is
   spliced into the authority URL.
"""

import json
import logging

import httpx
import pytest

from ckm365.config import ConfigError, Profile
from ckm365.graph import Graph
from ckm365.tools import Ctx, calendar, mail
from ckm365.tools.mail import disk

MAILBOX = "user@tenant-a.example"
OPTED = "opted-out@tenant-b.example"
OK = "fine@tenant-b.example"


class FakeAuth:
    def token(self):
        return "fake-token"

    def username(self):
        return MAILBOX


def _ctx(tmp_path, handler, *, exclusions=True, scope=None):
    kw = {}
    if exclusions:
        path = tmp_path / "exclusions.toml"
        path.write_text(f'[[entries]]\naddress = "{OPTED}"\n'
                        + (f'scope = "{scope}"\n' if scope else ""))
        kw["exclusions_file"] = str(path)
    ctx = Ctx(profiles={"tenant-a": Profile(
        name="tenant-a", tenant_id="t1", client_id="c1",
        default_mailbox=MAILBOX, **kw)}, write_enabled=True, send_enabled=True)
    ctx.set_graph("tenant-a", Graph(FakeAuth(), transport=httpx.MockTransport(handler)))
    return ctx


def _recorder(event=None):
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json=event or {})
        if request.method == "POST":
            return httpx.Response(201, json={"id": "e1", "subject": "s"})
        return httpx.Response(200, json={"id": "e1", "subject": "s"})
    return handler, seen


def _writes(seen):
    return [s for s in seen if s[0] in ("POST", "PATCH")]


# --- 1. calendar honours the exclusion list -------------------------------------

def test_create_event_refuses_an_excluded_attendee(tmp_path):
    handler, seen = _recorder()
    with pytest.raises(ValueError, match="exclusion list") as e:
        calendar.create_event(_ctx(tmp_path, handler), subject="s",
                              start="2026-12-07T09:00:00", end="2026-12-07T10:00:00",
                              attendees=[OK, OPTED])
    assert OPTED in str(e.value) and seen == []


def test_create_event_with_clean_attendees_goes_ahead(tmp_path):
    handler, seen = _recorder()
    calendar.create_event(_ctx(tmp_path, handler), subject="s",
                          start="2026-12-07T09:00:00", end="2026-12-07T10:00:00",
                          attendees=[OK])
    assert len(_writes(seen)) == 1


def test_update_event_refuses_when_it_would_notify_an_excluded_attendee(tmp_path):
    event = {"id": "e1", "subject": "s", "attendees": [
        {"emailAddress": {"address": OPTED}}]}
    handler, seen = _recorder(event)
    with pytest.raises(ValueError, match="exclusion list"):
        calendar.update_event(_ctx(tmp_path, handler), "e1", subject="moved")
    assert _writes(seen) == []


def test_respond_event_refuses_an_excluded_organiser(tmp_path):
    event = {"id": "e1", "subject": "s",
             "organizer": {"emailAddress": {"address": OPTED}}}
    handler, seen = _recorder(event)
    with pytest.raises(ValueError, match="exclusion list"):
        calendar.respond_event(_ctx(tmp_path, handler), "e1", "accept")
    assert _writes(seen) == []


def test_respond_without_sending_needs_no_lookup(tmp_path):
    handler, seen = _recorder()
    calendar.respond_event(_ctx(tmp_path, handler), "e1", "decline",
                           send_response=False)
    assert [m for m, _ in seen] == ["POST"]


def test_no_exclusion_list_means_no_extra_call(tmp_path):
    handler, seen = _recorder()
    calendar.respond_event(_ctx(tmp_path, handler, exclusions=False), "e1", "accept")
    assert [m for m, _ in seen] == ["POST"]


# --- 2. update_draft refuses our fence ids ------------------------------------

def _draft_handler():
    seen = []

    def handler(request):
        seen.append(request.method)
        body = {"id": "d1", "isDraft": True, "subject": "s",
                "toRecipients": [], "ccRecipients": [], "bccRecipients": []}
        if request.method == "PATCH":
            body["body"] = json.loads(request.content).get("body")
        return httpx.Response(200, json=body)
    return handler, seen


def test_update_draft_refuses_a_forged_fence(tmp_path):
    handler, seen = _draft_handler()
    with pytest.raises(ValueError, match="compose markers"):
        mail.update_draft(_ctx(tmp_path, handler), "d1",
                          body_html='<div id="ckm365-body-start"></div>x')
    assert "PATCH" not in seen


def test_update_draft_may_still_flatten_a_body_holding_a_quote(tmp_path):
    handler, seen = _draft_handler()
    mail.update_draft(_ctx(tmp_path, handler), "d1",
                      body_html='<p>hi</p><div id="divRplyFwdMsg">old</div>')
    assert "PATCH" in seen


# --- 3. no subject slug in the export log --------------------------------------

def test_already_exported_log_carries_no_file_name(tmp_path, caplog):
    imid = "<abc@tenant-b.example>"
    (tmp_path / "20261101_secret-merger-talks_1234abcd.md").write_text(
        f"---\ninternet_message_id: {json.dumps(imid)}\n---\nbody\n")

    def handler(request):
        return httpx.Response(200, json={"id": "m1", "internetMessageId": imid})
    with caplog.at_level(logging.INFO, logger="ckm365"):
        result = mail.export_message(_ctx(tmp_path, handler), "m1",
                                     str(tmp_path / "new.md"),
                                     dedupe_dir=str(tmp_path))
    assert "already_exported" in result
    assert "merger" not in caplog.text


# --- 4. write_atomic leaves an existing .part alone ----------------------------

def test_write_atomic_never_touches_an_existing_part_file(tmp_path):
    dest = tmp_path / "report.pdf"
    bystander = tmp_path / "report.pdf.part"
    bystander.write_text("someone else's")
    disk.write_atomic(dest, lambda part: part.write_bytes(b"new"))
    assert dest.read_bytes() == b"new"
    assert bystander.read_text() == "someone else's"

    def boom(part):
        part.write_bytes(b"half")
        raise RuntimeError("fail")
    with pytest.raises(RuntimeError):
        disk.write_atomic(tmp_path / "other.pdf", boom)
    assert bystander.read_text() == "someone else's"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["report.pdf", "report.pdf.part"]


# --- 5. check_recipients cannot probe paths -------------------------------------

def test_check_recipients_file_must_be_inside_the_attach_root(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("CKM365_ATTACH_ROOT", str(root))
    ctx = _ctx(tmp_path, lambda r: httpx.Response(500), exclusions=False)
    with pytest.raises(ValueError, match="outside"):
        mail.check_recipients(ctx, [OK], exclusions_file=str(tmp_path / "nope.toml"))
    inside = root / "list.toml"
    inside.write_text(f'[[entries]]\naddress = "{OPTED}"\n')
    warnings = mail.check_recipients(ctx, [OPTED], exclusions_file=str(inside))
    assert [w.address for w in warnings] == [OPTED]


# --- 6. tenant_id is a GUID or a domain ----------------------------------------

@pytest.mark.parametrize("tenant", [
    "00000000-0000-0000-0000-000000000000", "contoso.onmicrosoft.com", "t1"])
def test_good_tenant_ids_load(tenant):
    Profile(name="p", tenant_id=tenant, client_id="c")


@pytest.mark.parametrize("tenant", [
    "x/../common", "contoso.com/oauth2", "a..b", "x?y=1", " t1", ".t1", "a" * 254])
def test_tenant_ids_that_could_reshape_the_authority_are_refused(tenant):
    with pytest.raises(ConfigError, match="tenant_id"):
        Profile(name="p", tenant_id=tenant, client_id="c")


# --- review follow-ups ----------------------------------------------------------

def test_renaming_an_event_does_not_dodge_a_subject_scoped_entry(tmp_path):
    event = {"id": "e1", "subject": "Project Falcon review", "attendees": [
        {"emailAddress": {"address": OPTED}}]}
    handler, seen = _recorder(event)
    ctx = _ctx(tmp_path, handler, scope="falcon")
    with pytest.raises(ValueError, match="exclusion list"):
        calendar.update_event(ctx, "e1", subject="Review")
    assert _writes(seen) == []


@pytest.mark.parametrize("html", ['<div ID="ckm365-body-start"></div>',
                                  "<div id=ckm365-body-start></div>",
                                  '<div id = "ckm365-body-end"></div>'])
def test_fence_ids_are_caught_in_any_spelling(html):
    from ckm365.tools.mail.common import unfenced
    with pytest.raises(ValueError, match="compose markers"):
        unfenced(html, "body_html")


def test_exclusions_file_refusal_names_the_attach_root(tmp_path, monkeypatch):
    monkeypatch.setenv("CKM365_ATTACH_ROOT", str(tmp_path / "root"))
    (tmp_path / "root").mkdir()
    ctx = _ctx(tmp_path, lambda r: httpx.Response(500), exclusions=False)
    with pytest.raises(ValueError, match="CKM365_ATTACH_ROOT"):
        mail.check_recipients(ctx, [OK], exclusions_file=str(tmp_path / "x.toml"))
