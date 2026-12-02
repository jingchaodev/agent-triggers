"""Loading and validating Trigger files. Interface: load_yaml(path), schema_problems(spec)."""
from __future__ import annotations
import json
from pathlib import Path
import yaml
from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "spec" / "trigger.schema.json"
_validator = None


def _schema_validator() -> Draft202012Validator:
    global _validator
    if _validator is None:
        _validator = Draft202012Validator(json.loads(SCHEMA_PATH.read_text()))
    return _validator


def load_yaml(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text())


def schema_problems(spec: dict) -> list[str]:
    problems = []
    for err in sorted(_schema_validator().iter_errors(spec), key=lambda e: list(e.absolute_path)):
        where = ".".join(str(p) for p in err.absolute_path) or "(root)"
        problems.append(f"schema: {where}: {err.message}")
    return problems
