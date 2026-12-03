"""Validate Trigger folders against SPEC.md (layout, frontmatter, rules.yaml, samples index, verification record).

    python -m tools.validate [path]      # a trigger folder, its TRIGGER.md, or a collection directory (default: triggers)

Does not run the samples; `python -m tools.sample_tester` does that.
"""
from __future__ import annotations
import argparse
import sys
from triggerkit.spec import collection_problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="validate", description=__doc__.splitlines()[0])
    ap.add_argument("path", nargs="?", default="triggers")
    a = ap.parse_args(argv)
    results = collection_problems(a.path)
    if not results:
        print(f"no TRIGGER.md found under {a.path}")
        return 1
    ok = 0
    for folder, problems in results.items():
        if problems:
            print(f"FAIL {folder}")
            for p in problems:
                print(f"     - {p}")
        else:
            ok += 1
            print(f"ok   {folder}")
    print(f"{ok}/{len(results)} trigger folders valid")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
