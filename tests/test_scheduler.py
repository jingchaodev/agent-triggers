"""Scheduler: due-time logic, adaptive polling, failure backoff, polite deferral, derived triggers, restart, graceful stop."""
import json
import random
import subprocess
import sys
import threading
from pathlib import Path
import pytest
import yaml
from triggerkit.http import PoliteDeferral
from triggerkit.items import Item
from triggerkit.runtime import Runtime
from triggerkit.scheduler import Scheduler, Instance, load_config

T0 = 1_800_000_000.0  # fixed epoch for the fake clock


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class ScriptSource:
    """fetch() consumes scripted outcomes: list of items, or an Exception to raise."""
    account = "acct"

    def __init__(self, script):
        self.script = list(script)

    def fetch(self, cursor):
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(step, Exception):
            raise step
        return iter(step), "c"


def trigger(tid, interval="PT5M", **sched):
    return {"id": tid, "source": "email", "observe": {"method": "email_message"},
            "match": {"version": 1, "rules": {"field": "k", "op": "exists"}},
            "event": {"type": "demo.event", "summary": "s", "fields": ["k"]},
            "schedule": {"interval": interval, "jitter": 0, "backoff_factor": 2, "max_interval": "PT1H", **sched}}


def item(n, t="2026-12-01T00:00:00Z"):
    return Item(id=f"i{n}", time=t, fields={"k": n})


def make(tmp_path, instances, sources, clock=None, rng=None):
    clock = clock or Clock()
    rt = Runtime(tmp_path / "s.sqlite")
    emitted = []
    sch = Scheduler(rt, instances, lambda inst, now_iso: sources[inst.id], clock=clock, rng=rng or random.Random(0), emit=emitted.append)
    return sch, rt, clock, emitted


def state(rt, iid):
    with rt._connect() as c:
        r = c.execute("SELECT * FROM scheduler_state WHERE instance=?", (iid,)).fetchone()
    return dict(r) if r else None


def test_instances_run_when_due_and_not_before(tmp_path):
    src = {"a": ScriptSource([[item(1)], []])}
    sch, rt, clock, emitted = make(tmp_path, [Instance("a", trigger("a"))], src)
    assert [r["instance"] for r in sch.tick()] == ["a"]
    assert sch.tick() == []                      # not due yet
    clock.t += 299
    assert sch.tick() == []
    clock.t += 2
    assert [r["instance"] for r in sch.tick()] == ["a"]
    assert [e["id"] for e in emitted] == ["i1"]  # events are handed to the sink once


def test_empty_runs_back_off_adaptively_and_a_hit_resets_the_streak(tmp_path):
    src = {"a": ScriptSource([[], [], [item(1)], []])}
    sch, rt, clock, _ = make(tmp_path, [Instance("a", trigger("a"))], src)
    delays = []
    for _ in range(4):
        sch.tick()
        delays.append(state(rt, "a")["next_due"] - clock.t)
        clock.t = state(rt, "a")["next_due"]
    assert delays == [600.0, 1200.0, 300.0, 600.0]


def test_failures_back_off_exponentially_then_recover(tmp_path):
    src = {"a": ScriptSource([RuntimeError("boom"), RuntimeError("boom"), []])}
    sch, rt, clock, _ = make(tmp_path, [Instance("a", trigger("a"))], src)
    delays, errors = [], []
    for _ in range(3):
        res = sch.tick()
        errors.append(res[0]["error"])
        delays.append(state(rt, "a")["next_due"] - clock.t)
        clock.t = state(rt, "a")["next_due"]
    assert errors[0] and errors[1] and errors[2] is None
    assert delays[0] == 600.0 and delays[1] == 1200.0
    assert state(rt, "a")["failure_streak"] == 0 and state(rt, "a")["last_error"] is None


def test_polite_deferral_reschedules_exactly_and_is_not_a_failure(tmp_path):
    src = {"a": ScriptSource([PoliteDeferral("slow down", 777.0), []])}
    sch, rt, clock, _ = make(tmp_path, [Instance("a", trigger("a"))], src)
    res = sch.tick()
    assert res[0]["deferred"] == 777.0
    st = state(rt, "a")
    assert st["next_due"] - clock.t == 777.0 and st["failure_streak"] == 0


def test_a_source_factory_failure_is_contained_and_recorded(tmp_path):
    rt = Runtime(tmp_path / "s.sqlite")
    def factory(inst, now_iso):
        raise ValueError("credentials missing")
    sch = Scheduler(rt, [Instance("a", trigger("a"))], factory, clock=Clock(), rng=random.Random(0), emit=lambda e: None)
    res = sch.tick()
    assert "credentials missing" in res[0]["error"] and state(rt, "a")["failure_streak"] == 1


def test_polite_min_interval_is_a_floor_for_the_next_run(tmp_path):
    t = trigger("a", interval="PT1M")
    t["polite"] = {"min_interval": "PT30M"}
    sch, rt, clock, _ = make(tmp_path, [Instance("a", t)], {"a": ScriptSource([[item(1)]])})
    sch.tick()
    assert state(rt, "a")["next_due"] - clock.t == 1800.0


def test_derived_triggers_run_after_sources_in_the_same_tick_and_see_their_events(tmp_path):
    up = trigger("up")
    up["event"] = {"type": "billing.failed", "summary": "s", "fields": ["k"]}
    derived = {"id": "late", "source": "derived", "observe": {"method": "combination", "mode": "a_and_not_b", "within": "PT1S",
               "a": {"event_type": "billing.failed"}, "b": {"event_type": "billing.ok"}, "correlate_on": "k"},
               "event": {"type": "billing.unrecovered", "summary": "k={k}"}, "schedule": {"interval": "PT1H"}}
    sch, rt, clock, emitted = make(tmp_path, [Instance("late", derived), Instance("up", up)], {"up": ScriptSource([[item(1, "2026-12-01T00:00:00Z")]])})
    res = sch.tick()
    assert [r["instance"] for r in res] == ["up", "late"]
    assert [e["type"] for e in emitted] == ["billing.failed", "billing.unrecovered"]


def test_state_survives_a_restart_so_nothing_runs_early_or_twice(tmp_path):
    src = {"a": ScriptSource([[item(1)], [item(2)]])}
    sch, rt, clock, emitted = make(tmp_path, [Instance("a", trigger("a"))], src)
    sch.tick()
    sch2 = Scheduler(rt, [Instance("a", trigger("a"))], lambda i, n: src["a"], clock=clock, rng=random.Random(0), emit=emitted.append)
    assert sch2.tick() == []
    clock.t += 600
    assert [r["instance"] for r in sch2.tick()] == ["a"]
    assert [e["id"] for e in emitted] == ["i1", "i2"]


def test_stop_between_instances_finishes_the_current_one_and_run_forever_returns(tmp_path):
    stop = threading.Event()
    class StopAfter(ScriptSource):
        def fetch(self, cursor):
            stop.set()
            return super().fetch(cursor)
    src = {"a": StopAfter([[item(1)]]), "b": ScriptSource([[item(2)]])}
    sch, rt, clock, emitted = make(tmp_path, [Instance("a", trigger("a")), Instance("b", trigger("b"))], src)
    sch.run_forever(stop, wait=lambda s: None)
    assert [e["id"] for e in emitted] == ["i1"] and state(rt, "a") and state(rt, "b") is None


def test_run_forever_sleeps_until_the_next_due_time_capped_and_stops_on_event(tmp_path):
    stop = threading.Event()
    waits = []
    def wait(s):
        waits.append(s)
        if len(waits) == 2:
            stop.set()
    sch, rt, clock, _ = make(tmp_path, [Instance("a", trigger("a"))], {"a": ScriptSource([[]])})
    sch.run_forever(stop, wait=wait, max_sleep=120)
    assert waits[0] == 120 and len(waits) == 2   # next due in 600 s, capped at 120


def test_load_config_resolves_paths_and_validates(tmp_path):
    from triggerkit.spec import write_trigger
    write_trigger({**trigger("a"), "spec_version": 1, "description": "demo"}, tmp_path / "t")
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(yaml.safe_dump({"db": "state.sqlite", "instances": [
        {"trigger": "t", "id": "mine", "params": {"x": "y"}, "source": {"type": "mbox", "path": "box.mbox"}}]}))
    conf = load_config(cfg)
    assert conf.db == tmp_path / "state.sqlite"
    inst = conf.instances[0]
    assert (inst.id, inst.params, inst.source["path"]) == ("mine", {"x": "y"}, str(tmp_path / "box.mbox"))
    cfg.write_text(yaml.safe_dump({"instances": [{"trigger": "t"}]}))
    with pytest.raises(ValueError, match="source"):  # email trigger needs a source
        load_config(cfg)
    cfg.write_text(yaml.safe_dump({"instances": [{"trigger": "t", "source": {"type": "carrier-pigeon"}}]}))
    with pytest.raises(ValueError, match="carrier-pigeon"):
        load_config(cfg)
    cfg.write_text(yaml.safe_dump({"instances": [{"trigger": "t", "source": {"type": "eml", "path": "x"}}, {"trigger": "t", "source": {"type": "eml", "path": "x"}}]}))
    with pytest.raises(ValueError, match="duplicate"):
        load_config(cfg)


REPO = Path(__file__).resolve().parents[1]


def test_cli_loop_once_runs_every_due_instance_and_prints_events(tmp_path):
    feed = tmp_path / "feed.xml"
    feed.write_text('<rss><channel><item><title>Incident one</title><guid>g1</guid><pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate>'
                    '<description>&lt;p&gt;&lt;strong&gt;Investigating&lt;/strong&gt; - we are looking&lt;/p&gt;</description></item></channel></rss>')
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(yaml.safe_dump({"db": "s.sqlite", "instances": [
        {"trigger": str(REPO / "triggers/statuspage/cloud-status-incident-opened"), "source": {"type": "file", "path": str(feed)}}]}))
    out = subprocess.run([sys.executable, "-m", "triggerkit.cli", "run", "--loop", "--once", "--config", str(cfg)],
                         cwd=REPO, env={"PYTHONPATH": str(REPO / "runtime"), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    events = [json.loads(l) for l in out.stdout.splitlines() if l.startswith("{")]
    assert [e["type"] for e in events] == ["cloud.incident_opened"]


def test_cli_loop_stops_gracefully_on_sigterm(tmp_path):
    import signal
    import time
    beat = REPO / "triggers/derived/backup-success-missing"
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(yaml.safe_dump({"db": "s.sqlite", "instances": [{"trigger": str(beat)}]}))
    p = subprocess.Popen([sys.executable, "-m", "triggerkit.cli", "run", "--loop", "--config", str(cfg)], cwd=REPO,
                         env={"PYTHONPATH": str(REPO / "runtime"), "PATH": "/usr/bin:/bin"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.time() + 20
    started = ""
    while time.time() < deadline:
        line = p.stderr.readline()
        started += line
        if "scheduler started" in line:
            break
    p.send_signal(signal.SIGTERM)
    rc = p.wait(timeout=20)
    rest = p.stderr.read()
    assert rc == 0 and "scheduler stopped" in rest, (started, rest)
