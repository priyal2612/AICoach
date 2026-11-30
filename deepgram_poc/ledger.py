"""Usage ledger: one JSON object per line for every Deepgram session and call, so costs can be added up later
(~/.aicoach/deepgram/usage.jsonl, or DEEPGRAM_POC_LEDGER). Ids, counts, timings and costs only: never what was said."""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()


def path() -> Path:
    return Path(os.environ.get("DEEPGRAM_POC_LEDGER") or Path.home() / ".aicoach" / "deepgram" / "usage.jsonl")


def append(kind: str, record: dict[str, Any]) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"time": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "kind": kind, **record},
                      ensure_ascii=False, default=str)
    with _LOCK, target.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
