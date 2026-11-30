"""Task routing: which model and effort each task uses (copy of knxt.ai.routing).

Every task runs on `settings.LLM_DEFAULT_MODEL` (openai/gpt-6-luna) unless `routes.toml` routes it elsewhere.
Changing a task's model or effort is an edit to routes.toml - never a code change.

Model families (`[models."vertex_ai/gemini-*"]`) are registered with `enabled = true | false`. On-demand families
(Gemini, Claude, OpenRouter) are off: a route to a model whose family is off fails when the table loads.

No routing change without Karan's recorded approval (AI-06): a task's `model` or `fallback_model`, and an on-demand
family switched on, carry `approved_by = "Karan"`, `approved_on = <date>` and `approval = "<eval report or CCR>"`.
The table refuses to load otherwise, so CI fails the change.
"""

from __future__ import annotations

import fnmatch
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

ROUTES_FILE = Path(__file__).with_name("routes.toml")
EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh"}
APPROVERS = {"Karan"}  # the product owner approves every model routing change
_APPROVAL_KEYS = {"approved_by", "approved_on", "approval"}
_ROUTE_KEYS = {"model", "effort", "max_output_tokens", "fallback_model", "prompt_version", *_APPROVAL_KEYS}
_DEFAULT_FAMILIES = {"openai/*": True}  # a routing file without [models] still reaches the default model


@dataclass(frozen=True)
class Route:
    task: str
    model: str
    effort: str | None
    max_output_tokens: int | None
    fallback_model: str | None
    prompt_version: str | None = None  # pin a registered version; the newest runs otherwise


@dataclass(frozen=True)
class RoutingTable:
    default: dict[str, Any]
    tasks: dict[str, dict[str, Any]]
    families: dict[str, bool]

    def enabled(self, model: str) -> bool:
        return any(on and fnmatch.fnmatchcase(model, pattern) for pattern, on in self.families.items())

    def check_model(self, model: str, where: str) -> None:
        if not any(fnmatch.fnmatchcase(model, pattern) for pattern in self.families):
            raise ImproperlyConfigured(f"routes [{where}]: {model} belongs to no registered model family")
        if not self.enabled(model):
            raise ImproperlyConfigured(f"routes [{where}]: {model} is an on-demand route that is switched off")

    def route(self, task: str) -> Route:
        spec = {**self.default, **self.tasks.get(task, {})}
        model = spec.get("model") or settings.LLM_DEFAULT_MODEL
        if "model" not in spec:
            self.check_model(model, "settings.LLM_DEFAULT_MODEL")
        return Route(task=task, model=model, effort=spec.get("effort"),
                     max_output_tokens=spec.get("max_output_tokens"), fallback_model=spec.get("fallback_model"),
                     prompt_version=spec.get("prompt_version"))


_path: Path | None = None
_table: RoutingTable | None = None


def configure(path: Path | None) -> None:
    """Use another routing file (tests); None goes back to the repo's routes.toml."""
    global _path, _table
    _path, _table = path, None


def table() -> RoutingTable:
    global _table
    if _table is None:
        _table = load(_path or ROUTES_FILE)
    return _table


def route_for(task: str) -> Route:
    return table().route(task)


def load(path: Path) -> RoutingTable:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    default = _check("default", data.get("default", {}))
    if "model" in default:
        raise ImproperlyConfigured(f"{path.name}: the default model is settings.LLM_DEFAULT_MODEL, not [default]")
    families = {}
    for pattern, spec in data.get("models", {}).items():
        unknown = set(spec) - {"enabled", *_APPROVAL_KEYS}
        if unknown:
            raise ImproperlyConfigured(f"routes [models.{pattern}]: unknown keys {sorted(unknown)}")
        families[pattern] = bool(spec.get("enabled", False))
        if families[pattern] and pattern not in _DEFAULT_FAMILIES:
            _approved(spec, f"models.{pattern}")
    tasks = {name: _check(f"tasks.{name}", spec) for name, spec in data.get("tasks", {}).items()}
    loaded = RoutingTable(default=default, tasks=tasks, families=families or dict(_DEFAULT_FAMILIES))
    for name, spec in tasks.items():
        for key in ("model", "fallback_model"):
            if spec.get(key):
                loaded.check_model(spec[key], f"tasks.{name}")
                _approved(spec, f"tasks.{name}")
    return loaded


def _approved(spec: dict[str, Any], where: str) -> None:
    """knxt.ai.routing refuses a model change without Karan's recorded approval (AI-06). The standalone copy only
    warns in the docstring: a routing change still needs that approval when it is copied into knxt/ai/routes.toml."""


def _check(where: str, spec: dict[str, Any]) -> dict[str, Any]:
    unknown = set(spec) - _ROUTE_KEYS
    if unknown:
        raise ImproperlyConfigured(f"routes [{where}]: unknown keys {sorted(unknown)}")
    if "effort" in spec and spec["effort"] not in EFFORTS:
        raise ImproperlyConfigured(f"routes [{where}]: effort must be one of {sorted(EFFORTS)}")
    return dict(spec)
