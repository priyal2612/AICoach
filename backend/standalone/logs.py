"""Logging for both apps: one line per event with its fields (`extra=`), as text or JSON, to the console and to a
daily file.

* Text (default): `2026-11-19 17:20:01 INFO  standalone.ai.usage: ai usage task=... model=... cost_inr=0.6000`.
* JSON (`COACH_LOG_FORMAT=json`): one object per line with `severity`, as knxt-platform writes for Cloud Logging.
* The file: `COACH_LOG_FILE` (default `~/.aicoach/logs/coach-<date>.log`; `off` turns it off). A new file each day,
  never renamed, so two server processes (runserver's reloader) can share it on Windows.

Never log what anyone said or wrote, resumes, emails or phone numbers: ids, counts, timings and costs only.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from pathlib import Path
from typing import Any

_STANDARD = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {"message", "asctime", "taskName"}


def fields(record: logging.LogRecord) -> dict[str, Any]:
    return {k: v for k, v in vars(record).items() if k not in _STANDARD and not k.startswith("_")}


def _text(value: Any) -> str:
    text = str(value)
    return json.dumps(text, ensure_ascii=False) if (not text or " " in text or "=" in text) else text


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = (f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} {record.levelname:<7} {record.name}: "
                f"{record.getMessage()}")
        extra = fields(record)
        if extra:
            line += " " + " ".join(f"{k}={_text(v)}" for k, v in extra.items())
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"time": dt.datetime.fromtimestamp(record.created, dt.UTC).isoformat(timespec="milliseconds"),
               "severity": record.levelname, "logger": record.name, "message": record.getMessage(), **fields(record)}
        if record.exc_info:
            out["exception"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


class DailyFileHandler(logging.Handler):
    """Appends to `<stem>-YYYY-MM-DD<suffix>` next to `path`, switching file when the date changes."""

    def __init__(self, path: str) -> None:
        super().__init__()
        self.base = Path(path).expanduser()
        self._lock = threading.Lock()
        self._day = ""
        self._stream: Any = None

    def _file_for(self, day: str) -> Path:
        return self.base.with_name(f"{self.base.stem}-{day}{self.base.suffix or '.log'}")

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
            day = dt.date.today().isoformat()
            with self._lock:
                if day != self._day or self._stream is None:
                    if self._stream is not None:
                        self._stream.close()
                    target = self._file_for(day)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    self._stream, self._day = target.open("a", encoding="utf-8"), day
                self._stream.write(line + "\n")
                self._stream.flush()
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        with self._lock:
            if self._stream is not None:
                self._stream.close()
                self._stream = None
        super().close()


def config(fmt: str, level: str, file: str) -> dict[str, Any]:
    """The LOGGING setting."""
    formatter = "json" if fmt.lower() == "json" else "text"
    handlers: dict[str, Any] = {"console": {"class": "logging.StreamHandler", "formatter": formatter}}
    if file and file.lower() != "off":
        handlers["file"] = {"()": DailyFileHandler, "path": file, "formatter": formatter}
    names = list(handlers)
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"text": {"()": TextFormatter}, "json": {"()": JsonFormatter}},
        "handlers": handlers,
        "loggers": {**{name: {"handlers": names, "level": level, "propagate": False}
                       for name in ("ai_coach", "ai_interview", "platform_core", "platform", "workers")},
                    "standalone": {"handlers": names, "level": level, "propagate": False},
                    "django.request": {"handlers": names, "level": "WARNING", "propagate": False}},
    }
