"""Tiny command line over the Runtime: `python -m triggerkit.cli run <trigger.yaml> <folder> --db state.sqlite`."""
from __future__ import annotations
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from . import spec as specmod
from .runtime import Runtime
from .sources import EmlFolderSource


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="triggerkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run one email Trigger once over a folder of .eml files")
    run.add_argument("trigger")
    run.add_argument("folder")
    run.add_argument("--db", default="triggerkit.sqlite")
    run.add_argument("--account", default="local")
    run.add_argument("--now", default=None, help="ISO time (default: current UTC)")
    a = ap.parse_args(argv)
    trig = specmod.load_yaml(Path(a.trigger))
    if trig["observe"]["method"] != "email_message":
        print("the reference CLI only runs email_message Triggers", file=sys.stderr)
        return 2
    now = a.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rt = Runtime(a.db)
    before = len(rt.events(trig["id"]))
    rep = rt.run_once(trig, EmlFolderSource(Path(a.folder), a.account), now=now)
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
