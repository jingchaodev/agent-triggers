"""Gmail adapter: the official Gmail REST API, read-only, with the user's OWN OAuth credentials.

  - credentials come from environment variables or a private file path; never from the repository
  - only the scope https://www.googleapis.com/auth/gmail.readonly is accepted; the client only issues GET requests
  - incremental by historyId (history.list, messageAdded); if Gmail has expired the historyId (HTTP 404) the adapter
    falls back to a query `after:<time>` and takes a fresh historyId
  - messages are fetched as RFC 822 (format=raw) and mapped to the same Item shape as the .eml adapter, so every
    email Trigger runs unchanged

No third-party libraries: HTTP goes through an injectable transport, so tests use a fake Gmail.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
import secrets
import stat
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from .durations import parse_duration
from .http import DEFAULT_USER_AGENT, TransportError, UrllibTransport
from .items import Item
from .sources import parse_eml_bytes

READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
_HARMLESS_SCOPES = {"openid", "email", "profile"}


class GmailError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class GmailAuthError(GmailError):
    pass


# ---------------------------------------------------------------------------------------------- credentials
def _git_problem(path: Path) -> str | None:
    """None if the file is outside any git work tree or is git-ignored; else a reason. Uses git itself to decide."""
    here = path.resolve().parent
    try:
        inside = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=here, capture_output=True, text=True)
    except OSError:  # git not installed: fall back to looking for a .git directory
        if not any((d / ".git").exists() for d in [here, *here.parents]):
            return None
        return f"{path} may be inside a git repository (git is not installed to check); keep credentials outside any repository"
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return None
    ignored = subprocess.run(["git", "check-ignore", "-q", str(path.resolve())], cwd=here, capture_output=True).returncode == 0
    return None if ignored else f"{path} is inside a git repository and is not git-ignored; move it outside or add it to .gitignore"


@dataclass(frozen=True)
class GmailCredentials:
    client_id: str
    client_secret: str
    refresh_token: str

    def __repr__(self) -> str:  # never print secrets
        return "GmailCredentials(client_id=..., client_secret=..., refresh_token=...)"

    @classmethod
    def load(cls, env=None, path=None) -> "GmailCredentials":
        env = os.environ if env is None else env
        path = path or env.get("TRIGGERKIT_GMAIL_CREDENTIALS")
        if path:
            return cls._from_file(Path(path))
        names = ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN")
        missing = [n for n in names if not env.get(n)]
        if missing:
            raise GmailAuthError(
                "Gmail credentials not found: set " + ", ".join(missing) + " or point TRIGGERKIT_GMAIL_CREDENTIALS at a credentials file "
                "(create one with `python -m triggerkit.cli gmail-auth`)")
        return cls(env["GMAIL_CLIENT_ID"], env["GMAIL_CLIENT_SECRET"], env["GMAIL_REFRESH_TOKEN"])

    @classmethod
    def _from_file(cls, path: Path) -> "GmailCredentials":
        if not path.is_file():
            raise GmailAuthError(f"credentials file {path} does not exist")
        if os.name == "posix" and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise GmailAuthError(f"credentials file {path} is readable by other users; run: chmod 600 {path}")
        problem = _git_problem(path)
        if problem:
            raise GmailAuthError(problem)
        try:
            data = json.loads(path.read_text())
            return cls(data["client_id"], data["client_secret"], data["refresh_token"])
        except (ValueError, KeyError) as exc:
            raise GmailAuthError(f"credentials file {path} must be JSON with client_id, client_secret and refresh_token ({type(exc).__name__})") from None


def _form(body: dict) -> bytes:
    return urlencode(body).encode()


class GmailTokenProvider:
    def __init__(self, creds: GmailCredentials, transport=None, clock=time.time, timeout: float = 20.0):
        self._creds, self._t, self._clock, self._timeout = creds, transport or UrllibTransport(1_000_000), clock, timeout
        self._token, self._expires = None, 0.0

    def invalidate(self) -> None:
        self._token = None

    def access_token(self) -> str:
        if self._token and self._clock() < self._expires - 60:
            return self._token
        try:
            resp = self._t("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": DEFAULT_USER_AGENT}, self._timeout,
                           body=_form({"grant_type": "refresh_token", "client_id": self._creds.client_id,
                                       "client_secret": self._creds.client_secret, "refresh_token": self._creds.refresh_token}))
        except TransportError as exc:
            raise GmailError(f"could not reach the Google token endpoint: {exc}") from None
        data = _json(resp.body)
        if resp.status != 200 or "access_token" not in data:
            reason = data.get("error", f"HTTP {resp.status}")
            raise GmailAuthError(f"Google refused the refresh token ({reason}). It may be revoked or expired; run `python -m triggerkit.cli gmail-auth` again.", resp.status)
        check_scope(data.get("scope", ""))
        self._token, self._expires = data["access_token"], self._clock() + float(data.get("expires_in", 3600))
        return self._token


def check_scope(scope_string: str) -> None:
    scopes = set(scope_string.split())
    for s in scopes:
        short = s.rsplit("/", 1)[-1]
        if s == READONLY_SCOPE or short in _HARMLESS_SCOPES or s.startswith("https://www.googleapis.com/auth/userinfo."):
            continue
        raise GmailAuthError(f"credentials carry scope {s!r}; this adapter only accepts the read-only scope {READONLY_SCOPE}. Create new credentials with gmail-auth.")
    if READONLY_SCOPE not in scopes:
        raise GmailAuthError(f"credentials do not include the read-only Gmail scope {READONLY_SCOPE}")


def _json(body: bytes) -> dict:
    try:
        data = json.loads(body or b"{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


# ---------------------------------------------------------------------------------------------- client
class GmailClient:
    """GET-only client for the four calls the adapter needs. Cannot modify a mailbox: there is no write method."""

    def __init__(self, tokens: GmailTokenProvider, transport=None, timeout: float = 30.0):
        self._tokens, self._t, self._timeout = tokens, transport or UrllibTransport(35_000_000), timeout

    def _get(self, path: str, params: dict | None = None) -> dict:
        url = API + path + (("?" + urlencode(params)) if params else "")
        for attempt in (0, 1):
            try:
                resp = self._t("GET", url, {"Authorization": f"Bearer {self._tokens.access_token()}", "User-Agent": DEFAULT_USER_AGENT}, self._timeout)
            except TransportError as exc:
                raise GmailError(f"network error talking to Gmail: {exc}") from None
            if resp.status == 401 and attempt == 0:
                self._tokens.invalidate()
                continue
            if resp.status >= 400:
                msg = _json(resp.body).get("error", {})
                raise GmailError(f"Gmail API HTTP {resp.status}: {msg.get('message', '') if isinstance(msg, dict) else msg}", resp.status)
            return _json(resp.body)
        raise GmailError("Gmail API rejected the credentials twice", 401)

    def profile(self) -> dict:
        return self._get("/profile")

    def list_messages(self, q: str, page_token: str | None = None, max_results: int = 100) -> dict:
        params = {"q": q, "maxResults": max_results}
        if page_token:
            params["pageToken"] = page_token
        return self._get("/messages", params)

    def get_raw(self, message_id: str) -> dict:
        return self._get(f"/messages/{message_id}", {"format": "raw"})

    def history(self, start_history_id: str, page_token: str | None = None, label_id: str | None = None) -> dict:
        params = {"startHistoryId": start_history_id, "historyTypes": "messageAdded"}
        if label_id:
            params["labelId"] = label_id
        if page_token:
            params["pageToken"] = page_token
        return self._get("/history", params)


# ---------------------------------------------------------------------------------------------- source
def _iso_ms(ms) -> str:
    return datetime.fromtimestamp(int(ms) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


class GmailSource:
    """Cursor: JSON {"history_id", "last_time"}. `last_mode` reports how the last fetch ran (initial, history, query_fallback)."""

    def __init__(self, client: GmailClient, account: str, observed_at: str, query: str = "", initial_after: str = "P2D",
                 label_id: str | None = "INBOX", max_messages: int = 500, fallback_slack: str = "P1D"):
        self.account, self._c, self._at, self._q = account, client, observed_at, query
        self._initial, self._label, self._max, self._slack = parse_duration(initial_after), label_id, max_messages, parse_duration(fallback_slack)
        self.last_mode: str | None = None

    def fetch(self, cursor: str | None):
        state = json.loads(cursor) if cursor else None
        if state is None:
            self.last_mode = "initial"
            after = _epoch(self._at) - int(self._initial.total_seconds())
            items, hid = self._list(after)
        else:
            try:
                ids, hid = self._history(state["history_id"])
                items = self._load(ids)
                self.last_mode = "history"
            except GmailError as exc:
                if exc.status != 404:
                    raise
                self.last_mode = "query_fallback"
                items, hid = self._list(_epoch(state["last_time"]) - int(self._slack.total_seconds()))
        items.sort(key=lambda i: (i.time, i.id))
        last = max([i.time for i in items] + ([state["last_time"]] if state else []) or [self._at])
        return iter(items), json.dumps({"history_id": hid, "last_time": last}, sort_keys=True)

    def _list(self, after_epoch: int):
        hid = str(self._c.profile()["historyId"])  # taken BEFORE listing: nothing arriving meanwhile can be missed
        q = f"{self._q} after:{after_epoch}".strip()
        ids, token = [], None
        while len(ids) < self._max:
            page = self._c.list_messages(q, token)
            ids += [m["id"] for m in page.get("messages", [])]
            token = page.get("nextPageToken")
            if not token:
                break
        return self._load(ids[: self._max]), hid

    def _history(self, start: str):
        ids, token, hid = [], None, start
        while True:
            page = self._c.history(start, token, self._label)
            for rec in page.get("history", []):
                ids += [m["message"]["id"] for m in rec.get("messagesAdded", [])]
            hid = str(page.get("historyId", hid))
            token = page.get("nextPageToken")
            if not token:
                return ids, hid

    def _load(self, ids: list[str]) -> list[Item]:
        items, seen = [], set()
        for mid in ids:
            if mid in seen:
                continue
            seen.add(mid)
            try:
                msg = self._c.get_raw(mid)
            except GmailError as exc:
                if exc.status == 404:  # deleted since it was listed
                    continue
                raise
            raw = base64.urlsafe_b64decode(msg["raw"] + "=" * (-len(msg["raw"]) % 4))
            try:
                it = parse_eml_bytes(raw, fallback_time=_iso_ms(msg["internalDate"]) if msg.get("internalDate") else None, fallback_id=f"gmail:{mid}")
            except ValueError:
                continue
            items.append(Item(it.id, it.time, it.fields, raw_ref=f"gmail:{mid}"))
        return items


# ---------------------------------------------------------------------------------------------- authorisation helper
def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def build_auth_url(client_id: str, redirect_uri: str, challenge: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": READONLY_SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


def load_client_secret(path) -> tuple[str, str]:
    """Read the OAuth client JSON downloaded from Google Cloud Console (Desktop app): {"installed": {...}} or {"web": {...}}."""
    try:
        data = json.loads(Path(path).read_text())
        block = data.get("installed") or data.get("web")
        return block["client_id"], block["client_secret"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise GmailAuthError(f"{path} is not an OAuth client file (expected the JSON downloaded from Google Cloud Console)") from None


def write_credentials(path, creds: dict) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    problem = _git_problem(path)
    if problem:
        raise GmailAuthError(problem)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps(creds))
    os.chmod(path, 0o600)
    return path


def authorize(client_secret_path, out_path, transport=None, show=print, timeout: float = 300.0, port: int = 0) -> Path:
    """Interactive one-time consent for the read-only scope. Prints a URL for the user to open; a loopback
    listener on 127.0.0.1 receives the redirect; the refresh token is written to `out_path` (mode 600)."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    client_id, client_secret = load_client_secret(client_secret_path)
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    got: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            if q.get("state") != state or "code" not in q:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Invalid request.")
                return
            got.update(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Authorised. You can close this tab and return to the terminal.")
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    server = HTTPServer(("127.0.0.1", port), Handler)
    redirect = f"http://127.0.0.1:{server.server_address[1]}/"
    show(build_auth_url(client_id, redirect, challenge, state))
    timer = threading.Timer(timeout, server.shutdown)
    timer.start()
    try:
        server.serve_forever()
    finally:
        timer.cancel()
        server.server_close()
    if "code" not in got:
        raise GmailAuthError("no authorisation received before the timeout")
    t = transport or UrllibTransport(1_000_000)
    resp = t("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": DEFAULT_USER_AGENT}, 20.0,
             body=_form({"grant_type": "authorization_code", "code": got["code"], "client_id": client_id, "client_secret": client_secret,
                         "redirect_uri": redirect, "code_verifier": verifier}))
    data = _json(resp.body)
    if resp.status != 200 or "refresh_token" not in data:
        raise GmailAuthError(f"Google did not return a refresh token ({data.get('error', resp.status)})")
    check_scope(data.get("scope", ""))
    return write_credentials(out_path, {"client_id": client_id, "client_secret": client_secret, "refresh_token": data["refresh_token"]})
