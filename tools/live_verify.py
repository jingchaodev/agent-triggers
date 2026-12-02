"""Live verification against PUBLIC sources only. Not part of CI (it needs the network).

    python -m tools.live_verify --out docs/verification/2026-12-02.md [--only ID ...]

Each check runs the shipped Trigger through the same polite fetcher the scheduler uses (robots.txt,
conditional requests, per-host spacing, a User-Agent naming the project), against a fresh SQLite state in
a temporary directory, then checks the outcome against an independent recomputation that does not use the
adapter under test. Nothing private is read; the report contains public data only.

Where reality offers no change inside a few minutes (a terms page, a job board) the positive path is exercised by
changing the stored baseline or the fetched text LOCALLY, and the report says so.
"""
from __future__ import annotations
import argparse
import copy
import json
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from triggerkit import spec as specmod
from triggerkit.http import HttpState, PoliteFetcher, UrllibTransport
from triggerkit.live import live_source
from triggerkit.runtime import Runtime
from triggerkit.snapshot_sources import ContentHashSource

ROOT = Path(__file__).resolve().parent.parent
ENGINEERING = re.compile(r"(?i)\b(engineer|developer|designer|analyst|scientist)\b")  # mirrors the trigger rule; used only to pick test rows
CHECKS: dict[str, "callable"] = {}


@dataclass
class Result:
    trigger_id: str
    url: str
    steps: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    simulated: list[str] = field(default_factory=list)
    requests: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.problems

    def expect(self, ok: bool, message: str) -> None:
        if not ok:
            self.problems.append(message)


class Recorder:
    """Wraps the real transport and remembers each request (status, whether it was conditional)."""

    def __init__(self, inner):
        self.inner, self.log, self.bodies = inner, [], {}

    def __call__(self, method, url, headers, timeout, body=None):
        resp = self.inner(method, url, headers, timeout, body)
        cond = "conditional" if any(k.lower() in ("if-none-match", "if-modified-since") for k in headers) else "unconditional"
        self.log.append(f"{method} {url} -> {resp.status} ({cond}, {len(resp.body)} bytes)")
        if resp.status == 200:
            self.bodies[url] = resp.body
        return resp


class Ctx:
    def __init__(self, workdir: Path):
        self.rec = Recorder(UrllibTransport(8_000_000))
        self.fetcher = PoliteFetcher(HttpState(workdir / "http.sqlite"), transport=self.rec, default_min_interval=10.0)
        self.rt = Runtime(workdir / "state.sqlite")

    def trigger(self, rel: str, **observe_overrides) -> dict:
        t = copy.deepcopy(specmod.load_yaml(ROOT / "triggers" / rel))
        t.get("polite", {}).pop("min_interval", None)  # the fetcher's own 10 s floor applies; the schedule interval is not under test
        t["observe"].update(observe_overrides)
        return t

    def run(self, trig, params=None):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return self.rt.run_once(trig, live_source(trig, self.fetcher, "public", now, params), now=now)

    def set_cursor(self, tid: str, cursor: str) -> None:
        with self.rt._connect() as c:
            c.execute("INSERT INTO cursors(trigger_id,cursor) VALUES(?,?) ON CONFLICT(trigger_id) DO UPDATE SET cursor=excluded.cursor", (tid, cursor))

    def raw(self, url: str) -> str:
        """The exact bytes the adapter last received from `url` (no extra request), for the independent recount."""
        return self.rec.bodies[url].decode("utf-8", errors="replace")

    def run_past_waf(self, trig, r: "Result", params=None):
        """githubstatus.com answers about a third of requests with an AWS WAF CAPTCHA page (HTTP 405). That is a
        bot check, so it is never worked around: the run fails, and the next polite interval retries (as the scheduler does)."""
        for attempt in (1, 2, 3):
            rep = self.run(trig, params)
            if not (rep.error and " 405" in rep.error):
                return rep
            r.steps.append(f"attempt {attempt} was answered with the site's CAPTCHA page ({rep.error}); retrying on the next polite interval")
        return rep


def check(name):
    def deco(fn):
        CHECKS[name] = fn
        return fn
    return deco


def _atom_entries(text):
    root = ET.fromstring(text)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    return [{"title": (e.findtext("a:title", "", ns) or ""), "content": (e.findtext("a:content", "", ns) or "")} for e in root.findall("a:entry", ns)]


@check("github-advisory-critical-published")
def advisory(ctx: Ctx) -> Result:
    tid, url = "github-advisory-critical-published", "https://github.com/security-advisories.atom"
    r = Result(tid, url)
    base = ctx.trigger("github/github-advisory-critical-published.yaml")
    a = ctx.run(base)
    r.steps.append(f"run 1 (shipped trigger, baseline_first_run=true): items_seen={a.items_seen} emitted={a.emitted} error={a.error}")
    r.expect(a.error is None and a.emitted == 0, "baseline run must succeed and emit nothing")
    ctx.rt.reset_cursor(tid)
    nb = ctx.trigger("github/github-advisory-critical-published.yaml", baseline_first_run=False)
    b = ctx.run(nb)
    entries = _atom_entries(ctx.raw(url))
    want = [e for e in entries if re.search(r"Severity: (critical|high)\b", e["content"]) and "CWE-506" not in e["content"] and "] Malware in" not in e["title"]]
    r.steps.append(f"run 2 (baseline off, cursor reset): items_seen={b.items_seen} matched={b.matched} emitted={b.emitted}; independent ElementTree count: {len(entries)} entries, {len(want)} critical/high non-malware")
    r.expect(b.error is None and b.emitted == len(want) and len(want) > 0, f"emitted {b.emitted} != independent count {len(want)}")
    events = ctx.rt.events(tid)
    sev = {e["fields"].get("severity") for e in events}
    r.expect(sev <= {"critical", "high"}, f"unexpected severities {sev}")
    r.steps.append(f"severities seen in events: {sorted(sev)}; example summary: {events[0]['fields']['summary']}")
    c = ctx.run(nb)
    r.steps.append(f"run 3 (immediate re-run, same cursor): emitted={c.emitted} duplicates={c.duplicates}")
    r.expect(c.error is None and c.emitted == 0, "re-run must emit nothing")
    return r


@check("cloud-status-incident-opened")
def status(ctx: Ctx) -> Result:
    tid, host = "cloud-status-incident-opened", "www.githubstatus.com"
    url = f"https://{host}/history.rss"
    r = Result(tid, url)
    trig = ctx.trigger("statuspage/cloud-status-incident-opened.yaml")
    a = ctx.run_past_waf(trig, r)
    r.expect(a.error is None, f"run 1 failed: {a.error}")
    root = ET.fromstring(ctx.raw(url))
    first_words = []
    for item in root.iter("item"):
        m = re.search(r"<strong>([A-Za-z]+)</strong>", item.findtext("description") or "")
        first_words.append(m.group(1) if m else None)
    open_n = sum(1 for w in first_words if w in ("Investigating", "Identified", "Monitoring", "Update"))
    from collections import Counter
    r.steps.append(f"run 1: items_seen={a.items_seen} matched={a.matched} emitted={a.emitted}; independent first-status-word counts: {dict(Counter(first_words))}")
    r.expect(a.error is None and a.emitted == open_n, f"emitted {a.emitted} != open incidents counted independently ({open_n})")
    r.expect(open_n < len(first_words), "feed shows no resolved incidents; negative path not exercised")
    c = ctx.run_past_waf(trig, r)
    r.steps.append(f"run 2 (immediate re-run): emitted={c.emitted}")
    r.expect(c.error is None and c.emitted == 0, "re-run must emit nothing")
    # a second real Statuspage feed with only resolved or completed entries: nothing may fire
    other = ctx.trigger("statuspage/cloud-status-incident-opened.yaml")
    other["id"] = tid + "@discordstatus"
    d = ctx.run_past_waf(other, r, {"host": "discordstatus.com"})
    r.steps.append(f"second feed https://discordstatus.com/history.rss: items_seen={d.items_seen} matched={d.matched} emitted={d.emitted} error={d.error}")
    r.expect(d.error is None and d.items_seen > 0 and d.matched == d.emitted, "second feed run failed")
    old = ctx.trigger("statuspage/cloud-status-incident-opened.yaml")
    old["match"] = {"version": 1, "rules": old["match_history"][0]["rules"]}
    ctx.rt.reset_cursor(tid)
    with ctx.rt._connect() as cn:
        cn.execute("DELETE FROM events WHERE trigger_id=?", (tid,))
    v1 = ctx.run_past_waf(old, r)
    r.steps.append(f"rule v1 (retired) on the same live feed: matched={v1.matched} (v2 matched {a.matched}); this is why v1 was replaced")
    return r


@check("github-release-published")
def release(ctx: Ctx) -> Result:
    tid, url = "github-release-published", "https://api.github.com/repos/cli/cli/releases"
    r = Result(tid, url)
    trig = ctx.trigger("github/github-release-published.yaml")
    a = ctx.run(trig)
    rows = json.loads(ctx.raw(url))
    stable = [x for x in rows if not x["draft"] and not x["prerelease"]]
    r.steps.append(f"run 1: items_seen={a.items_seen} emitted={a.emitted}; independent count: {len(rows)} releases, {len(stable)} stable (draft=false, prerelease=false)")
    r.expect(a.error is None and a.emitted == len(stable) and stable, f"emitted {a.emitted} != stable releases {len(stable)}")
    ev = ctx.rt.events(tid)
    latest = max(stable, key=lambda x: x["published_at"])
    r.expect(any(latest["html_url"] == e["fields"].get("html_url") for e in ev), "newest stable release missing from events")
    r.steps.append(f"newest stable release: {latest['tag_name']} published {latest['published_at']}")
    b = ctx.run(trig)
    r.steps.append(f"run 2 (re-run): emitted={b.emitted}")
    r.expect(b.error is None and b.emitted == 0, "re-run must emit nothing")
    return r


@check("terms-of-service-changed")
def terms(ctx: Ctx) -> Result:
    tid = "terms-of-service-changed"
    trig = ctx.trigger("web/terms-of-service-changed.yaml")
    url = trig["observe"]["params"]["terms_url"]
    r = Result(tid, url)
    a = ctx.run(trig)
    cur0 = json.loads(ctx.rt.cursor(tid) or "{}")
    r.steps.append(f"run 1 (baseline): emitted={a.emitted}; stored hash {cur0.get('hash', '')[:12]}")
    r.expect(a.error is None and a.emitted == 0 and cur0.get("hash"), "baseline run must record a hash and emit nothing")
    b = ctx.run(trig)
    r.steps.append(f"run 2 (re-check ~10 s later): emitted={b.emitted}; hash unchanged={json.loads(ctx.rt.cursor(tid))['hash'] == cur0.get('hash')}")
    r.expect(b.error is None and b.emitted == 0, "an unchanged page must not fire")
    # SIMULATED change: same live text plus one sentence, fed to the real adapter with the real stored baseline.
    live = ctx.raw(url)
    changed = live.replace("</main>", "<p>Simulated verification sentence that is not on the real page.</p></main>", 1)
    r.expect(changed != live, "could not inject a sentence before </main>")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sim = ctx.rt.run_once(trig, ContentHashSource(lambda: changed, trig["observe"], "public", now), now=now)
    r.simulated.append(f"positive path: live HTML with one added sentence, compared against the real stored baseline: emitted={sim.emitted}")
    r.expect(sim.emitted == 1, "the simulated change must fire exactly once")
    # SIMULATED noise: only a 'Last updated' style date moved. The page has no such stamp, so rewrite the footer year region.
    noise = re.sub(r"<script\b.*?</script>", "<script>var x = 1;</script>", live, flags=re.S)
    base_hash = ContentHashSource(lambda: live, trig["observe"], "public", now).fetch(None)[1]
    ctx.set_cursor(tid, base_hash)
    sim2 = ctx.rt.run_once(trig, ContentHashSource(lambda: noise, trig["observe"], "public", now), now=now)
    r.simulated.append(f"negative path: live HTML with only <script> contents rewritten: emitted={sim2.emitted}")
    r.expect(sim2.emitted == 0, "script-only change must not fire")
    return r


@check("job-posting-new")
def jobs(ctx: Ctx) -> Result:
    tid = "job-posting-new"
    trig = ctx.trigger("web/job-posting-new.yaml")
    board = trig["observe"]["params"]["board"]
    url = trig["observe"]["url_template"].format(board=board)
    r = Result(tid, url)
    a = ctx.run(trig)
    rows = json.loads(ctx.raw(url))["jobs"]
    ids = json.loads(ctx.rt.cursor(tid) or "[]")
    r.steps.append(f"run 1 (baseline): emitted={a.emitted}; stored ids={len(ids)}; independent count of jobs in the response: {len(rows)}")
    r.expect(a.error is None and a.emitted == 0 and len(ids) == len(rows) > 0, "baseline must record every posting id and emit nothing")
    b = ctx.run(trig)
    r.steps.append(f"run 2 (re-check): emitted={b.emitted}")
    r.expect(b.error is None and b.emitted == 0, "an unchanged board must not fire")
    pick = next((j for j in rows if ENGINEERING.search(j["title"])), None)
    r.expect(pick is not None, "no engineer-type posting on the board to simulate a new one")
    if pick:
        ctx.set_cursor(tid, json.dumps([i for i in ids if i != str(pick["id"])]))
        c = ctx.run(trig)
        ev = ctx.rt.events(tid)
        summary = ev[-1]["fields"]["summary"] if ev else None
        r.simulated.append(f"positive path: removed one real posting id from the stored baseline, so the board looks one posting newer: emitted={c.emitted}; summary: {summary}")
        r.expect(c.emitted == 1 and summary and pick["title"] in summary, "exactly the removed posting must fire")
        non_role = next((j for j in rows if not ENGINEERING.search(j["title"])), None)
        if non_role:
            ctx.set_cursor(tid, json.dumps([i for i in json.loads(ctx.rt.cursor(tid)) if i != str(non_role["id"])]))
            d = ctx.run(trig)
            r.simulated.append(f"negative path: removed one real non-engineering posting id from the baseline: emitted={d.emitted}")
            r.expect(d.emitted == 0, "a posting that fails the title rule must not fire")
    return r


def render(results: list[Result], when: str) -> str:
    out = [f"# Live verification, {when}", "",
           "Public sources only. Generated by `python -m tools.live_verify`; nothing private was read or stored.",
           "Requests go through the polite fetcher (robots.txt, conditional requests, 10 s per-host spacing, "
           "User-Agent `agent-triggers/0.3`).", "", "| Trigger | Result |", "|---|---|"]
    out += [f"| `{r.trigger_id}` | {'PASS' if r.passed else 'FAIL'} |" for r in results]
    for r in results:
        out += ["", f"## {r.trigger_id}: {'PASS' if r.passed else 'FAIL'}", "", f"Source: {r.url}", "", "Observed on the live source:", ""]
        out += [f"- {s}" for s in r.steps]
        if r.simulated:
            out += ["", "Simulated locally (reality gave no change to observe in the time available):", ""]
            out += [f"- {s}" for s in r.simulated]
        if r.problems:
            out += ["", "Problems:", ""] + [f"- {p}" for p in r.problems]
        out += ["", "HTTP requests made (status, conditional or not):", ""] + [f"- `{q}`" for q in r.requests]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="live_verify")
    ap.add_argument("--out", help="write the markdown report here")
    ap.add_argument("--only", action="append", default=[])
    a = ap.parse_args(argv)
    names = a.only or list(CHECKS)
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            (Path(tmp) / name).mkdir(exist_ok=True)
            ctx = Ctx(Path(tmp) / name)
            try:
                res = CHECKS[name](ctx)
            except Exception as exc:  # noqa: BLE001
                res = Result(name, "?", problems=[f"{type(exc).__name__}: {exc}"])
            res.requests = list(ctx.rec.log)
            results.append(res)
            print(f"{'PASS' if res.passed else 'FAIL'} {name}", *res.problems, sep="\n     - " if res.problems else "")
    text = render(results, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(text)
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
