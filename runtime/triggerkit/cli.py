"""Command line over the Runtime.

  triggerkit run <trigger-folder> <folder-or-file> --db state.sqlite [--now ISO] [--no-baseline]
      one run over local input: a folder of .eml files, an .mbox file, an RSS/Atom file, or a saved page / JSON list
  triggerkit run <trigger-folder> --live [--param key=value ...] --db state.sqlite
      one run against the live web source named by the trigger (polite fetcher: robots.txt, conditional requests, spacing)
  triggerkit run --loop --config config.yaml [--once]
      the scheduler: poll every configured instance on its own interval, run derived triggers, stop cleanly on SIGINT/SIGTERM
  triggerkit derive <trigger-folder> --db state.sqlite
      absence / combination over Events already stored
  triggerkit gmail-auth --client-secret client_secret.json --out ~/.config/agent-triggers/gmail.json
      one-time consent for the read-only Gmail scope
"""
from __future__ import annotations
import argparse
import json
import signal
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from . import spec as specmod
from .runtime import Runtime
from .snapshot_sources import ContentHashSource, ListDiffSource
from .sources import EmlFolderSource, FeedFileSource, JsonListSource, MboxSource


def _local_source(trig: dict, location: Path, account: str, now: str, baseline: bool | None):
    obs = trig["observe"]
    method = obs["method"]
    if method == "email_message":
        return MboxSource(location, account) if location.is_file() else EmlFolderSource(location, account)
    if method == "feed_item":
        base = obs.get("baseline_first_run", False) if baseline is None else baseline
        return FeedFileSource(location, account, now, baseline_first_run=base)
    if method == "json_item":
        return JsonListSource(lambda: location.read_text(), obs, account, now)
    if method in ("list_diff", "content_hash"):
        cls = ListDiffSource if method == "list_diff" else ContentHashSource
        return cls(lambda: location.read_text(), obs, account, now)
    raise ValueError(f"the reference CLI cannot run observation method {method!r} over local input")


def _now(a) -> str:
    return a.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _print_events(rt: Runtime, tid: str, before: int) -> None:
    for ev in rt.events(tid)[before:]:
        print(json.dumps(ev, sort_keys=True), flush=True)


def _fetcher(db):
    from .http import HttpState, PoliteFetcher
    return PoliteFetcher(HttpState(db))


def _loop(a) -> int:
    from .scheduler import Scheduler, default_source_factory, load_config
    if not a.config:
        print("error: --loop needs --config", file=sys.stderr)
        return 2
    try:
        conf = load_config(a.config)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    db = a.db or conf.db
    rt = Runtime(db)
    sch = Scheduler(rt, conf.instances, default_source_factory(_fetcher(db)), emit=lambda ev: print(json.dumps(ev, sort_keys=True), flush=True))
    log = lambda msg: print(f"# {datetime.now(timezone.utc):%H:%M:%SZ} {msg}", file=sys.stderr, flush=True)  # noqa: E731
    if a.once:
        results = sch.tick()
        for r in results:
            log(f"{r['instance']}: " + (f"error: {r['error']}" if r["error"] else f"deferred {r['deferred']}s" if r["deferred"] else f"ok emitted={r['emitted']}"))
        return 1 if any(r["error"] for r in results) else 0
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    print(f"scheduler started: {len(conf.instances)} instance(s), db={db}", file=sys.stderr, flush=True)
    sch.run_forever(stop, log=log)
    print("scheduler stopped", file=sys.stderr, flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="triggerkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run a Trigger once (local input or --live), or the scheduler (--loop)")
    run.add_argument("trigger", nargs="?")
    run.add_argument("location", nargs="?")
    run.add_argument("--no-baseline", action="store_true", help="feed_item only: emit existing entries on the first run")
    run.add_argument("--live", action="store_true", help="fetch the trigger's web source over HTTP (polite fetcher)")
    run.add_argument("--param", action="append", default=[], metavar="KEY=VALUE", help="override an observe.params value (with --live)")
    run.add_argument("--loop", action="store_true", help="run the scheduler from --config")
    run.add_argument("--once", action="store_true", help="with --loop: a single pass, then exit (cron-friendly)")
    run.add_argument("--config")
    run.add_argument("--account", default="local")
    der = sub.add_parser("derive", help="evaluate an absence or combination Trigger over stored Events")
    der.add_argument("trigger")
    auth = sub.add_parser("gmail-auth", help="one-time consent for the read-only Gmail scope; writes a private credentials file")
    auth.add_argument("--client-secret", required=True, help="OAuth client JSON (Desktop app) downloaded from Google Cloud Console")
    auth.add_argument("--out", required=True, help="where to write the credentials (outside any git repo, mode 600)")
    for p in (run, der):
        p.add_argument("--db", default=None)
        p.add_argument("--now", default=None, help="ISO time (default: current UTC)")
    a = ap.parse_args(argv)

    if a.cmd == "gmail-auth":
        from .gmail import GmailAuthError, authorize
        try:
            path = authorize(a.client_secret, a.out, show=lambda url: print("Open this URL in a browser and approve read-only access:\n\n" + url + "\n", file=sys.stderr, flush=True))
        except GmailAuthError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"wrote {path} (mode 600). Next: export TRIGGERKIT_GMAIL_CREDENTIALS={path}", file=sys.stderr)
        return 0

    if a.cmd == "run" and a.loop:
        return _loop(a)
    if a.cmd == "run" and (not a.trigger or (not a.live and not a.location)):
        print("error: run needs <trigger> and <location> (or --live, or --loop --config)", file=sys.stderr)
        return 2
    trig = specmod.load_trigger(Path(a.trigger))
    now = _now(a)
    db = a.db or "triggerkit.sqlite"
    rt = Runtime(db)
    before = len(rt.events(trig["id"]))
    try:
        if a.cmd == "run" and a.live:
            from .live import live_source
            params = dict(p.split("=", 1) for p in a.param if "=" in p)
            rep = rt.run_once(trig, live_source(trig, _fetcher(db), a.account, now, params), now=now)
        elif a.cmd == "run":
            rep = rt.run_once(trig, _local_source(trig, Path(a.location), a.account, now, False if a.no_baseline else None), now=now)
        else:
            rep = rt.run_derived(trig, now=now)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if rep.error:
        print(f"error: {rep.error}", file=sys.stderr)
        return 1
    _print_events(rt, trig["id"], before)
    print(f"# {trig['id']}: seen={rep.items_seen} prefilter={rep.prefilter_passed} matched={rep.matched} emitted={rep.emitted} dup={rep.duplicates} item_errors={len(rep.item_errors)}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
