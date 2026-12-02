"""Gmail adapter against a fake Gmail REST API (synthetic JSON shaped like the documented responses). No network, no real account."""
import base64
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import pytest
from triggerkit import spec as specmod
from triggerkit.gmail import (GmailAuthError, GmailClient, GmailCredentials, GmailError, GmailSource, GmailTokenProvider, READONLY_SCOPE)
from triggerkit.http import Response
from triggerkit.runtime import Runtime
from triggerkit.sources import EmlFolderSource

REPO = Path(__file__).resolve().parents[1]
BILLING = REPO / "triggers/email/billing-payment-failed.yaml"
SAMPLES = BILLING.with_name(BILLING.stem + ".samples")
NOW = "2026-12-02T12:00:00Z"
CREDS = {"client_id": "cid.apps.example", "client_secret": "csecret-value", "refresh_token": "rtoken-value"}


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def msg_bytes(subject, mid, date="Tue, 01 Dec 2026 09:00:00 -0800", frm="Billing <billing@billing.example.com>", body="We could not charge your card for $5.00."):
    return (f"From: {frm}\r\nTo: you@example.com\r\nSubject: {subject}\r\nDate: {date}\r\nMessage-ID: <{mid}>\r\n"
            f"MIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n").encode()


class FakeGmail:
    def __init__(self, page_size=100):
        self.messages, self.history, self.calls, self.token_calls = {}, [], [], 0
        self.history_id, self.expired_before, self.scope, self.page = 1000, 0, READONLY_SCOPE, page_size
        self.valid_refresh, self.expire_tokens = "rtoken-value", False

    def add(self, raw, labels=("INBOX",), internal_ms=1796144400000):
        mid = f"g{len(self.messages) + 1}"
        self.history_id += 1
        self.messages[mid] = {"raw": raw, "labels": list(labels), "ms": internal_ms}
        self.history.append({"id": str(self.history_id), "ids": [mid], "labels": list(labels)})
        return mid

    def remove(self, mid):
        del self.messages[mid]

    def _json(self, status, obj):
        return Response(status, {"content-type": "application/json"}, json.dumps(obj).encode())

    def __call__(self, method, url, headers, timeout, body=None):
        u = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        self.calls.append((method, u.path, q, dict(headers)))
        if u.netloc == "oauth2.googleapis.com":
            self.token_calls += 1
            form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            if form.get("refresh_token") != self.valid_refresh:
                return self._json(400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
            return self._json(200, {"access_token": f"tok{self.token_calls}", "expires_in": 3600, "scope": self.scope, "token_type": "Bearer"})
        assert u.netloc == "gmail.googleapis.com" and method == "GET", (method, url)
        if headers.get("Authorization") != f"Bearer tok{self.token_calls}" or self.expire_tokens:
            self.expire_tokens = False
            return self._json(401, {"error": {"code": 401, "message": "Invalid Credentials"}})
        path = u.path.replace("/gmail/v1/users/me", "")
        if path == "/profile":
            return self._json(200, {"emailAddress": "you@example.com", "messagesTotal": len(self.messages), "historyId": str(self.history_id)})
        if path == "/messages":
            after = int(q["q"].split("after:")[1].split()[0]) if "after:" in q.get("q", "") else 0
            ids = sorted(m for m, v in self.messages.items() if v["ms"] / 1000 > after)
            start = int(q.get("pageToken", 0))
            page = ids[start:start + self.page]
            out = {"messages": [{"id": m, "threadId": m} for m in page], "resultSizeEstimate": len(ids)}
            if start + self.page < len(ids):
                out["nextPageToken"] = str(start + self.page)
            return self._json(200, out)
        if path.startswith("/messages/"):
            mid = path.rsplit("/", 1)[1]
            if mid not in self.messages:
                return self._json(404, {"error": {"code": 404, "message": "Requested entity was not found."}})
            assert q.get("format") == "raw"
            m = self.messages[mid]
            return self._json(200, {"id": mid, "threadId": mid, "labelIds": m["labels"], "internalDate": str(m["ms"]), "raw": b64(m["raw"])})
        if path == "/history":
            start = int(q["startHistoryId"])
            if start < self.expired_before:
                return self._json(404, {"error": {"code": 404, "message": "Requested entity was not found."}})
            recs = [h for h in self.history if int(h["id"]) > start and (not q.get("labelId") or q["labelId"] in h["labels"])]
            off = int(q.get("pageToken", 0))
            page = recs[off:off + self.page]
            out = {"historyId": str(self.history_id), "history": [{"id": h["id"], "messagesAdded": [{"message": {"id": i}} for i in h["ids"]]} for h in page]}
            if off + self.page < len(recs):
                out["nextPageToken"] = str(off + self.page)
            return self._json(200, out)
        return self._json(404, {})


def client_for(fake, creds=CREDS, clock=lambda: 1000.0):
    prov = GmailTokenProvider(GmailCredentials(**creds), fake, clock=clock)
    return GmailClient(prov, fake)


def gets(fake, path):
    return [c for c in fake.calls if c[1].endswith(path)]


# ------------------------------------------------------------------ credentials
def test_credentials_from_environment_variables_and_a_clear_error_that_names_but_never_prints_values():
    env = {"GMAIL_CLIENT_ID": "a", "GMAIL_CLIENT_SECRET": "b", "GMAIL_REFRESH_TOKEN": "c"}
    assert GmailCredentials.load(env=env).refresh_token == "c"
    with pytest.raises(GmailAuthError) as exc:
        GmailCredentials.load(env={"GMAIL_CLIENT_ID": "secret-id-value"})
    assert "GMAIL_CLIENT_SECRET" in str(exc.value) and "secret-id-value" not in str(exc.value)


def test_credentials_from_a_private_file_and_refused_when_group_or_world_readable(tmp_path):
    f = tmp_path / "gmail.json"
    f.write_text(json.dumps(CREDS))
    os.chmod(f, 0o600)
    assert GmailCredentials.load(env={}, path=f).client_id == CREDS["client_id"]
    os.chmod(f, 0o644)
    with pytest.raises(GmailAuthError, match="chmod 600"):
        GmailCredentials.load(env={}, path=f)


def test_credentials_file_inside_a_git_repo_is_refused_unless_ignored(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    f = tmp_path / "token.json"
    f.write_text(json.dumps(CREDS))
    os.chmod(f, 0o600)
    with pytest.raises(GmailAuthError, match="git"):
        GmailCredentials.load(env={}, path=f)
    (tmp_path / ".gitignore").write_text("token.json\n")
    assert GmailCredentials.load(env={}, path=f).refresh_token == CREDS["refresh_token"]


def test_path_can_come_from_the_environment(tmp_path):
    f = tmp_path / "c.json"
    f.write_text(json.dumps(CREDS))
    os.chmod(f, 0o600)
    assert GmailCredentials.load(env={"TRIGGERKIT_GMAIL_CREDENTIALS": str(f)}).client_secret == CREDS["client_secret"]


# ------------------------------------------------------------------ token provider and client
def test_access_token_is_refreshed_once_and_cached_until_it_expires():
    fake, now = FakeGmail(), [1000.0]
    prov = GmailTokenProvider(GmailCredentials(**CREDS), fake, clock=lambda: now[0])
    assert prov.access_token() == prov.access_token() == "tok1" and fake.token_calls == 1
    now[0] += 3600
    assert prov.access_token() == "tok2"


def test_tokens_with_more_than_read_only_gmail_scope_are_refused():
    for scope in ("https://www.googleapis.com/auth/gmail.modify", f"{READONLY_SCOPE} https://mail.google.com/",
                  f"{READONLY_SCOPE} https://www.googleapis.com/auth/gmail.send"):
        fake = FakeGmail()
        fake.scope = scope
        with pytest.raises(GmailAuthError, match="read-only"):
            GmailTokenProvider(GmailCredentials(**CREDS), fake).access_token()


def test_revoked_refresh_token_gives_a_helpful_error_without_the_secret():
    fake = FakeGmail()
    fake.valid_refresh = "other"
    with pytest.raises(GmailAuthError) as exc:
        GmailTokenProvider(GmailCredentials(**CREDS), fake).access_token()
    assert "gmail-auth" in str(exc.value) and CREDS["client_secret"] not in str(exc.value) and CREDS["refresh_token"] not in str(exc.value)


def test_client_only_ever_sends_get_requests_to_gmail_with_a_bearer_token():
    fake = FakeGmail()
    c = client_for(fake)
    c.profile()
    fake.add(msg_bytes("s", "a@x"))
    c.list_messages("after:1")
    c.get_raw("g1")
    c.history("1000")
    api = [x for x in fake.calls if "oauth2" not in x[1] and x[1].startswith("/gmail")]
    assert api and {m for m, *_ in api} == {"GET"}
    assert all(h["Authorization"].startswith("Bearer ") for *_, h in api)


def test_a_401_refreshes_the_token_once_and_retries():
    fake = FakeGmail()
    c = client_for(fake)
    c.profile()
    fake.expire_tokens = True
    assert c.profile()["emailAddress"] == "you@example.com" and fake.token_calls == 2


def test_other_api_errors_raise_gmail_error_with_the_status():
    fake = FakeGmail()
    c = client_for(fake)
    with pytest.raises(GmailError) as exc:
        c.get_raw("missing")
    assert exc.value.status == 404


# ------------------------------------------------------------------ source
def make_source(fake, **kw):
    return GmailSource(client_for(fake), account="you@example.com", observed_at=NOW, **kw)


def test_first_run_lists_by_after_query_and_takes_the_history_id_from_before_the_listing():
    fake = FakeGmail()
    fake.add(msg_bytes("Payment failed", "p1@x"))
    items, cursor = make_source(fake, query="from:billing", initial_after="P3D").fetch(None)
    items = list(items)
    assert [i.id for i in items] == ["p1@x"] and items[0].raw_ref == "gmail:g1"
    listing = gets(fake, "/messages")[0][2]["q"]
    assert "from:billing" in listing and "after:" in listing
    order = [c[1].rsplit("/", 1)[1] for c in fake.calls if c[1].startswith("/gmail")]
    assert order.index("profile") < order.index("messages")
    assert json.loads(cursor)["history_id"] == "1001"


def test_incremental_runs_use_history_and_fetch_only_new_messages():
    fake = FakeGmail()
    fake.add(msg_bytes("old", "old@x"))
    src = make_source(fake)
    _, cursor = src.fetch(None)
    fake.calls.clear()
    new = fake.add(msg_bytes("new payment failed", "new@x", date="Wed, 02 Dec 2026 08:00:00 -0800"))
    items, cursor2 = src.fetch(cursor)
    assert [i.id for i in items] == ["new@x"]
    assert not gets(fake, "/messages") and [c[1].rsplit("/", 1)[1] for c in gets(fake, new)] == [new]
    assert json.loads(cursor2)["history_id"] == "1002"
    fake.calls.clear()
    items, cursor3 = src.fetch(cursor2)
    assert list(items) == [] and not [c for c in fake.calls if c[1].rsplit("/", 1)[-1].startswith("g")]


def test_history_requests_ask_for_added_messages_in_the_inbox_by_default_and_page_through_results():
    fake = FakeGmail(page_size=2)
    src = make_source(fake)
    _, cursor = src.fetch(None)
    for n in range(5):
        fake.add(msg_bytes(f"m{n}", f"m{n}@x", date=f"Wed, 02 Dec 2026 0{n}:00:00 -0800"))
    fake.add(msg_bytes("sent", "sent@x"), labels=("SENT",))
    items, _ = src.fetch(cursor)
    assert [i.id for i in items] == [f"m{n}@x" for n in range(5)]
    q = gets(fake, "/history")[0][2]
    assert q["historyTypes"] == "messageAdded" and q["labelId"] == "INBOX"
    assert len(gets(fake, "/history")) == 3


def test_messages_deleted_between_history_and_fetch_are_skipped_and_duplicates_are_collapsed():
    fake = FakeGmail()
    src = make_source(fake)
    _, cursor = src.fetch(None)
    a = fake.add(msg_bytes("a", "a@x"))
    b = fake.add(msg_bytes("b", "b@x"))
    fake.history.append({"id": str(fake.history_id), "ids": [b], "labels": ["INBOX"]})  # same id again
    fake.remove(a)
    items, _ = src.fetch(cursor)
    assert [i.id for i in items] == ["b@x"]


def test_expired_history_falls_back_to_a_query_after_the_last_seen_time_and_resets_the_cursor():
    fake = FakeGmail()
    fake.add(msg_bytes("old", "old@x", date="Mon, 30 Nov 2026 09:00:00 -0800"), internal_ms=1796058000000)
    src = make_source(fake)
    _, cursor = src.fetch(None)
    fake.add(msg_bytes("missed", "missed@x", date="Wed, 02 Dec 2026 08:00:00 -0800"), internal_ms=1796227200000)
    fake.expired_before = 10_000  # every old historyId is now too old
    fake.calls.clear()
    items, cursor2 = src.fetch(cursor)
    ids = [i.id for i in items]
    assert "missed@x" in ids and src.last_mode == "query_fallback"
    assert gets(fake, "/history") and gets(fake, "/messages")
    assert json.loads(cursor2)["history_id"] == str(fake.history_id)


def test_listing_pages_and_max_messages_cap():
    fake = FakeGmail(page_size=2)
    for n in range(5):
        fake.add(msg_bytes(f"m{n}", f"m{n}@x", date=f"Wed, 02 Dec 2026 0{n}:00:00 -0800"))
    items, _ = make_source(fake, initial_after="P30D", max_messages=3).fetch(None)
    assert len(list(items)) == 3 and len(gets(fake, "/messages")) >= 2


def test_gmail_and_eml_folder_produce_identical_events_for_the_same_messages(tmp_path):
    trigger = specmod.load_yaml(BILLING)
    fake = FakeGmail()
    for f in sorted(SAMPLES.rglob("*.eml")):
        fake.add(f.read_bytes(), internal_ms=1796144400000)
    rt_g, rt_e = Runtime(tmp_path / "g.sqlite"), Runtime(tmp_path / "e.sqlite")
    rt_g.run_once(trigger, make_source(fake, initial_after="P3650D"), now=NOW)
    rt_e.run_once(trigger, EmlFolderSource(SAMPLES, "you@example.com"), now=NOW)
    strip = lambda evs: sorted((e["id"], e["type"], json.dumps(e["fields"], sort_keys=True)) for e in evs)
    assert strip(rt_g.events("billing-payment-failed")) == strip(rt_e.events("billing-payment-failed")) and rt_g.events("billing-payment-failed")


def test_a_message_without_a_date_header_uses_gmails_internal_date():
    fake = FakeGmail()
    raw = b"From: A <a@billing.example.com>\r\nSubject: Payment failed\r\nMessage-ID: <nodate@x>\r\n\r\nbody\r\n"
    fake.add(raw, internal_ms=1796227200000)
    (item,) = list(make_source(fake, initial_after="P3650D").fetch(None)[0])
    assert item.time == "2026-12-02T16:00:00Z"


# ------------------------------------------------------------------ mbox alternative
def test_mbox_file_source_gives_the_same_events_as_the_eml_folder(tmp_path):
    import mailbox
    from triggerkit.sources import MboxSource
    trigger = specmod.load_yaml(BILLING)
    box = mailbox.mbox(str(tmp_path / "export.mbox"))
    for f in sorted(SAMPLES.rglob("*.eml")):
        box.add(mailbox.mboxMessage(f.read_bytes()))
    box.add(mailbox.mboxMessage(b"Subject: no id and no date\r\n\r\nx\r\n"))  # skipped, not fatal
    box.close()
    rt_m, rt_e = Runtime(tmp_path / "m.sqlite"), Runtime(tmp_path / "e.sqlite")
    r = rt_m.run_once(trigger, MboxSource(tmp_path / "export.mbox", "you@example.com"), now=NOW)
    rt_e.run_once(trigger, EmlFolderSource(SAMPLES, "you@example.com"), now=NOW)
    strip = lambda evs: sorted((e["id"], json.dumps(e["fields"], sort_keys=True)) for e in evs)
    assert r.error is None and strip(rt_m.events("billing-payment-failed")) == strip(rt_e.events("billing-payment-failed"))


# ------------------------------------------------------------------ authorisation helper (loopback + PKCE)
def test_auth_url_requests_only_the_read_only_scope_with_pkce_and_offline_access():
    from triggerkit.gmail import build_auth_url, pkce_pair
    verifier, challenge = pkce_pair()
    q = parse_qs(urlsplit(build_auth_url("cid", "http://127.0.0.1:5555/", challenge, "st")).query)
    assert q["scope"] == [READONLY_SCOPE] and q["access_type"] == ["offline"] and q["prompt"] == ["consent"]
    assert q["code_challenge_method"] == ["S256"] and q["response_type"] == ["code"] and q["state"] == ["st"]
    assert base64.urlsafe_b64encode(__import__("hashlib").sha256(verifier.encode()).digest()).decode().rstrip("=") == challenge


def test_client_secret_file_formats_are_read(tmp_path):
    from triggerkit.gmail import load_client_secret
    for key in ("installed", "web"):
        f = tmp_path / f"{key}.json"
        f.write_text(json.dumps({key: {"client_id": "i", "client_secret": "s"}}))
        assert load_client_secret(f) == ("i", "s")
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    with pytest.raises(GmailAuthError):
        load_client_secret(bad)


def test_authorize_runs_the_loopback_flow_and_writes_a_private_credentials_file(tmp_path):
    import threading
    import urllib.request
    from triggerkit.gmail import authorize
    secret = tmp_path / "client_secret.json"
    secret.write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}))
    exchanged = {}

    def transport(method, url, headers, timeout, body=None):
        exchanged.update({k: v[0] for k, v in parse_qs(body.decode()).items()})
        return Response(200, {}, json.dumps({"access_token": "a", "refresh_token": "NEW-REFRESH", "scope": READONLY_SCOPE, "expires_in": 3600}).encode())

    urls = []
    out = tmp_path / "creds" / "gmail.json"
    result = {}
    t = threading.Thread(target=lambda: result.update(path=authorize(secret, out, transport=transport, show=urls.append, timeout=10)))
    t.start()
    for _ in range(100):
        if urls:
            break
        __import__("time").sleep(0.05)
    q = parse_qs(urlsplit(urls[0]).query)
    redirect = q["redirect_uri"][0]
    assert redirect.startswith("http://127.0.0.1:")
    urllib.request.urlopen(f"{redirect}?code=AUTHCODE&state={q['state'][0]}", timeout=5).read()
    t.join(10)
    saved = json.loads(out.read_text())
    assert saved == {"client_id": "cid", "client_secret": "csec", "refresh_token": "NEW-REFRESH"}
    assert (out.stat().st_mode & 0o777) == 0o600
    assert exchanged["code"] == "AUTHCODE" and exchanged["grant_type"] == "authorization_code" and exchanged["code_verifier"]
    assert GmailCredentials.load(env={}, path=out).refresh_token == "NEW-REFRESH"


def test_authorize_refuses_a_wrong_state_and_over_broad_scopes(tmp_path):
    import threading
    import urllib.request, urllib.error
    from triggerkit.gmail import authorize
    secret = tmp_path / "cs.json"
    secret.write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}))
    broad = lambda *a, **k: Response(200, {}, json.dumps({"refresh_token": "r", "scope": "https://mail.google.com/"}).encode())
    urls, err = [], []

    def run():
        try:
            authorize(secret, tmp_path / "o" / "c.json", transport=broad, show=urls.append, timeout=10)
        except GmailAuthError as exc:
            err.append(str(exc))
    t = threading.Thread(target=run)
    t.start()
    for _ in range(100):
        if urls:
            break
        __import__("time").sleep(0.05)
    q = parse_qs(urlsplit(urls[0]).query)
    redirect = q["redirect_uri"][0]
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(f"{redirect}?code=x&state=WRONG", timeout=5)
    urllib.request.urlopen(f"{redirect}?code=x&state={q['state'][0]}", timeout=5).read()
    t.join(10)
    assert err and "read-only" in err[0] and not (tmp_path / "o" / "c.json").exists()
