"""Tiny command line over the Runtime (local files only, no network).

  python -m triggerkit.cli run <trigger.yaml> <folder-or-file> --db state.sqlite [--now ISO] [--no-baseline]
      email_message: a folder of .eml files; feed_item: an RSS/Atom file;
      list_diff / content_hash: a saved copy of the page
  python -m triggerkit.cli derive <trigger.yaml> --db state.sqlite [--now ISO]
      absence / combination: evaluated over Events already stored in the database
"""
from __future__ import annotations
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from . import spec as specmod
from .runtime import Runtime
from .snapshot_sources import ContentHashSource, ListDiffSource
from .sources import EmlFolderSource, FeedFileSource


def _source(trig: dict, location: Path, account: str, now: str, baseline: bool | None):
    obs = trig["observe"]
    method = obs["method"]
    if method == "email_message":
        return EmlFolderSource(location, account)
    if method == "feed_item":
        base = obs.get("baseline_first_run", False) if baseline is None else baseline
        return FeedFileSource(location, account, now, baseline_first_run=base)
    if method in ("list_diff", "content_hash"):
        cls = ListDiffSource if method == "list_diff" else ContentHashSource
        return cls(lambda: location.read_text(), obs, account, now)
    raise ValueError(f"the reference CLI cannot run observation method {method!r} (live fetching and browsers are not implemented)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="triggerkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run one Trigger once over local input")
    run.add_argument("trigger")
    run.add_argument("location")
    run.add_argument("--no-baseline", action="store_true", help="feed_item only: emit existing entries on the first run")
    der = sub.add_parser("derive", help="evaluate an absence or combination Trigger over stored Events")
    der.add_argument("trigger")
    for p in (run, der):
        p.add_argument("--db", default="triggerkit.sqlite")
        p.add_argument("--now", default=None, help="ISO time (default: current UTC)")
    run.add_argument("--account", default="local")
    a = ap.parse_args(argv)
    trig = specmod.load_yaml(Path(a.trigger))
    now = a.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rt = Runtime(a.db)
    before = len(rt.events(trig["id"]))
    try:
        if a.cmd == "run":
            rep = rt.run_once(trig, _source(trig, Path(a.location), a.account, now, False if a.no_baseline else None), now=now)
        else:
            rep = rt.run_derived(trig, now=now)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if rep.error:
        print(f"error: {rep.error}", file=sys.stderr)
        return 1
    for ev in rt.events(trig["id"])[before:]:
        print(json.dumps(ev, sort_keys=True))
    print(f"# {trig['id']}: seen={rep.items_seen} prefilter={rep.prefilter_passed} matched={rep.matched} emitted={rep.emitted} dup={rep.duplicates} item_errors={len(rep.item_errors)}",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
