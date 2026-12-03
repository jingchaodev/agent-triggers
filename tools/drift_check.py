"""Drift checker (stub-level). Interface: check(trigger, recent_items, now) and propose_repair(...).

check() is real: it runs the current Match Rules over recent Items, computes Match Rate and applies
health.detect_drift. propose_repair() is a deliberate stub (ticket T-12): the LLM step is out of scope
for the reference draft.
"""
from __future__ import annotations
import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from triggerkit import spec as specmod
from triggerkit.health import detect_drift
from triggerkit.match import evaluate
from triggerkit.sources import EmlFolderSource


@dataclass
class DriftCheckReport:
    verdict: str
    rate: float | None
    prefilter_passed: int
    matched: int
    unmatched_examples: list[str] = field(default_factory=list)


def check(trigger: dict, recent_items, now: str, max_examples: int = 5) -> DriftCheckReport:
    passed = matched = 0
    examples: list[str] = []
    for item in recent_items:
        out = evaluate(trigger, item)
        if out.prefilter_passed:
            passed += 1
            if out.matched:
                matched += 1
            elif len(examples) < max_examples:
                examples.append(str(item.fields.get("subject") or item.fields.get("title") or item.id))
    stats = [{"at": now, "prefilter_passed": passed, "matched": matched}]
    cfg = trigger.get("health") or {"baseline_match_rate": 0.5}
    # a single synthetic window anchored at `now` can never be 'silent'; silence needs run history
    rep = detect_drift(cfg, stats, now) if passed else detect_drift({k: v for k, v in cfg.items() if k != "expected_silence"}, stats, now)
    return DriftCheckReport(rep.verdict, rep.rate, rep.prefilter_passed, rep.matched, examples)


def propose_repair(trigger: dict, unmatched_items, samples):
    """Contract for T-12: return a candidate Rule Version (plain Trigger fragment) or raise."""
    raise NotImplementedError("propose_repair is a stub: see docs/tickets T-12 (Repair contract)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check an email Trigger for drift over a folder of .eml files")
    ap.add_argument("trigger", help="trigger folder")
    ap.add_argument("folder", nargs="?", help="folder of .eml files (default: the trigger's samples/, all of them)")
    ap.add_argument("--now", required=True, help="ISO time, e.g. 2026-12-02T12:00:00Z")
    a = ap.parse_args(argv)
    trig = specmod.load_trigger(Path(a.trigger))
    folder = Path(a.folder) if a.folder else specmod.samples_dir(a.trigger)
    items, _ = EmlFolderSource(folder, "local").fetch(None)
    rep = check(trig, list(items), a.now)
    print(f"{trig['id']}: {rep.verdict} (match rate {rep.rate}, {rep.matched}/{rep.prefilter_passed} prefilter-passing items matched)")
    for ex in rep.unmatched_examples:
        print(f"  unmatched: {ex}")
    return 1 if rep.verdict == "drift" else 0


if __name__ == "__main__":
    sys.exit(main())
