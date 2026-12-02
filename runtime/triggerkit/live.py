"""Build a Source for a Trigger that observes the web, reading through a PoliteFetcher.

observe.url_template may contain {placeholders}; values come from observe.params, overridden per instance.
The Trigger's `polite.min_interval` is passed to the fetcher as the floor for that request.
"""
from __future__ import annotations
import re
from urllib.parse import urlsplit
from .durations import parse_duration
from .snapshot_sources import ContentHashSource, ListDiffSource
from .sources import FeedSource, JsonListSource

WEB_METHODS = ("feed_item", "json_item", "list_diff", "content_hash")
_BAD_VALUE = re.compile(r"[\s\x00-\x1f]")


def observe_url(observe: dict, overrides: dict | None = None) -> str:
    params = {**(observe.get("params") or {}), **(overrides or {})}
    for name, value in params.items():
        if _BAD_VALUE.search(str(value)):
            raise ValueError(f"parameter {name!r} contains whitespace or control characters")
    template = observe["url_template"]
    try:
        url = template.format(**params)
    except KeyError as exc:
        raise ValueError(f"url_template needs parameter {exc.args[0]!r}") from exc
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError(f"only http and https URLs can be observed, got {url!r}")
    return url


def live_source(trigger: dict, fetcher, account: str, observed_at: str, params: dict | None = None):
    obs = trigger["observe"]
    method = obs["method"]
    if method not in WEB_METHODS:
        raise ValueError(f"observation method {method!r} has no live web source")
    url = observe_url(obs, params)
    polite = (trigger.get("polite") or {}).get("min_interval")
    floor = parse_duration(polite).total_seconds() if polite else None
    get_text = lambda: fetcher.get_text(url, min_interval=floor)  # noqa: E731
    if method == "feed_item":
        return FeedSource(get_text, account, observed_at, baseline_first_run=obs.get("baseline_first_run", False))
    if method == "json_item":
        return JsonListSource(get_text, obs, account, observed_at)
    cls = ListDiffSource if method == "list_diff" else ContentHashSource
    return cls(get_text, obs, account, observed_at)
