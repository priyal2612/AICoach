"""Prompt registry. Each app registers its tasks' prompts from its own prompts.py at startup:

    register_prompt("jd_writer", "v1", JD_WRITER, JobDescriptionDraft)

* A task's prompt is versioned (`v1`, `v1.1`, `v2`): a registered version never changes - edit by adding a version.
  The newest version runs unless routes.toml pins `prompt_version` for the task.
* The template is the system instructions only: the task input always travels separately, as untrusted data.
* The version that ran is recorded on every UsageRecord. An unregistered task is a typed error (UnknownTask).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel

from standalone.ai.errors import UnknownTask

TASK_NAME = re.compile(r"^[a-z][a-z0-9_]{1,79}$")
VERSION = re.compile(r"^v\d+(?:\.\d+)*$")


@dataclass(frozen=True)
class Prompt:
    task: str
    version: str
    template: str
    output_model: type[BaseModel]


_PROMPTS: dict[str, dict[str, Prompt]] = {}


def _order(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version[1:].split("."))


def register(task: str, version: str, template: str, output_model: type[BaseModel]) -> Prompt:
    if not TASK_NAME.match(task):
        raise ValueError(f"task names are snake_case ({TASK_NAME.pattern}), got {task!r}")
    if not VERSION.match(version):
        raise ValueError(f"prompt versions look like v1, v1.1, v2 - got {version!r}")
    if not template.strip():
        raise ValueError(f"the {task} {version} template is empty")
    if not (isinstance(output_model, type) and issubclass(output_model, BaseModel)):
        raise TypeError("output_model must be a pydantic BaseModel subclass")
    prompt = Prompt(task, version, template.strip(), output_model)
    existing = _PROMPTS.get(task, {}).get(version)
    if existing is not None and existing != prompt:
        raise ValueError(f"{task} {version} is already registered differently; register a new version instead")
    _PROMPTS.setdefault(task, {})[version] = prompt
    return prompt


def get(task: str, version: str | None = None) -> Prompt:
    """The prompt for a task: the given version, or the newest."""
    versions = _PROMPTS.get(task)
    if not versions:
        raise UnknownTask(f"No prompt is registered for the AI task {task!r}.", task=task)
    if version is None:
        return versions[max(versions, key=_order)]
    if version not in versions:
        raise UnknownTask(f"The AI task {task!r} has no prompt version {version!r}.", task=task)
    return versions[version]


def registered() -> dict[str, list[str]]:
    """task -> its versions, oldest first."""
    return {task: sorted(versions, key=_order) for task, versions in sorted(_PROMPTS.items())}


def snapshot() -> dict[str, dict[str, Prompt]]:
    return {task: dict(versions) for task, versions in _PROMPTS.items()}


def restore(saved: dict[str, dict[str, Prompt]]) -> None:
    """Put the registry back as it was (tests that register throwaway prompts)."""
    _PROMPTS.clear()
    _PROMPTS.update({task: dict(versions) for task, versions in saved.items()})
