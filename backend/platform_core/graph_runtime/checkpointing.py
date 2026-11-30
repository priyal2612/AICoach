"""A LangGraph checkpoint saver on the Django database (SQLite here, MySQL in knxt, PostgreSQL elsewhere).

Each checkpoint is stored whole (state included), with the writes of tasks that were still pending. This is what
lets a graph stop at `interrupt()` (an interview waiting for an answer, the Coach waiting for a confirmation) and
continue in a later request, on any server.

LangGraph saves checkpoints from background threads (and parallel branches run in threads too), but Django
database connections belong to the thread that opened them. So writes made during a run are buffered per graph
thread id (`deferred_writes(thread_id)`) and flushed to the database by the calling thread when the run ends - also
when it fails, so a run can resume from its last checkpoint. Wrap every invoke of a checkpointed graph in it.

Checkpoints are NOT business records. The apps keep their own rows (sessions, turns, reports) as the source of truth
and save them in deterministic nodes; a checkpoint only remembers where a graph run stopped. Each app documents how
it recovers when the two disagree (docs/architecture/03-interview.md, "Checkpoints and recovery").
"""

from __future__ import annotations

import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

from platform_core.models import GraphCheckpoint, GraphWrite

_PENDING: dict[str, list[tuple[str, tuple[Any, ...]]]] = {}  # graph thread id -> buffered writes
_LOCK = threading.Lock()


@contextmanager
def deferred_writes(thread_id: str) -> Iterator[None]:
    """Buffer the checkpoint writes of runs on `thread_id` and save them from this thread when the block ends."""
    with _LOCK:
        _PENDING[thread_id] = []
    try:
        yield
    finally:
        with _LOCK:
            todo = _PENDING.pop(thread_id, [])
        for kind, args in todo:
            getattr(saver(), f"_{kind}_now")(*args)


def _buffered(config: RunnableConfig, item: tuple[str, tuple[Any, ...]]) -> bool:
    with _LOCK:
        buffer = _PENDING.get(config["configurable"]["thread_id"])
        if buffer is None:
            return False
        buffer.append(item)
        return True


class DjangoCheckpointSaver(BaseCheckpointSaver[int]):
    """Synchronous saver (the apps run graphs with invoke). Thread ids are the owning record's id."""

    def _tuple(self, row: GraphCheckpoint) -> CheckpointTuple:
        cfg = row.configurable()
        writes = GraphWrite.objects.filter(thread_id=row.thread_id, namespace=row.namespace,
                                           checkpoint_id=row.checkpoint_id).order_by("task_id", "idx")
        return CheckpointTuple(
            config={"configurable": cfg},
            checkpoint=self.serde.loads_typed((row.type, bytes(row.checkpoint))),
            metadata=self.serde.loads_typed((row.metadata_type, bytes(row.metadata))),
            parent_config=({"configurable": {**cfg, "checkpoint_id": row.parent_id}} if row.parent_id else None),
            pending_writes=[(w.task_id, w.channel, self.serde.loads_typed((w.type, bytes(w.value)))) for w in writes],
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        c = config["configurable"]
        rows = GraphCheckpoint.objects.filter(thread_id=c["thread_id"], namespace=c.get("checkpoint_ns", ""))
        if checkpoint_id := get_checkpoint_id(config):
            rows = rows.filter(checkpoint_id=checkpoint_id)
        row = rows.order_by("-checkpoint_id").first()
        return self._tuple(row) if row else None

    def list(self, config: RunnableConfig | None, *, filter: dict[str, Any] | None = None,
             before: RunnableConfig | None = None, limit: int | None = None) -> Iterator[CheckpointTuple]:
        rows = GraphCheckpoint.objects.all()
        if config:
            rows = rows.filter(thread_id=config["configurable"]["thread_id"])
            if "checkpoint_ns" in config["configurable"]:
                rows = rows.filter(namespace=config["configurable"]["checkpoint_ns"])
        if before and (before_id := get_checkpoint_id(before)):
            rows = rows.filter(checkpoint_id__lt=before_id)
        found = 0
        for row in rows.order_by("-checkpoint_id"):
            t = self._tuple(row)
            if filter and not all(t.metadata.get(k) == v for k, v in filter.items()):
                continue
            yield t
            found += 1
            if limit and found >= limit:
                return

    def put(self, config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata,
            new_versions: ChannelVersions) -> RunnableConfig:
        c = config["configurable"]
        if not _buffered(config, ("put", (config, checkpoint, metadata))):
            self._put_now(config, checkpoint, metadata)
        return {"configurable": {"thread_id": c["thread_id"], "checkpoint_ns": c.get("checkpoint_ns", ""),
                                 "checkpoint_id": checkpoint["id"]}}

    def _put_now(self, config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata) -> None:
        c = config["configurable"]
        kind, blob = self.serde.dumps_typed(checkpoint)
        meta_kind, meta = self.serde.dumps_typed(get_checkpoint_metadata(config, metadata))
        GraphCheckpoint.objects.update_or_create(
            thread_id=c["thread_id"], namespace=c.get("checkpoint_ns", ""), checkpoint_id=checkpoint["id"],
            defaults={"parent_id": c.get("checkpoint_id") or "", "type": kind, "checkpoint": blob,
                      "metadata_type": meta_kind, "metadata": meta})

    def put_writes(self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str,
                   task_path: str = "") -> None:
        if not _buffered(config, ("put_writes", (config, list(writes), task_id, task_path))):
            self._put_writes_now(config, writes, task_id, task_path)

    def _put_writes_now(self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str,
                        task_path: str = "") -> None:
        c = config["configurable"]
        key = {"thread_id": c["thread_id"], "namespace": c.get("checkpoint_ns", ""),
               "checkpoint_id": c["checkpoint_id"], "task_id": task_id}
        for idx, (channel, value) in enumerate(writes):
            slot = WRITES_IDX_MAP.get(channel, idx)
            kind, blob = self.serde.dumps_typed(value)
            fields = {"channel": channel, "type": kind, "value": blob, "task_path": task_path}
            if slot < 0:  # special channels (errors, interrupts, resume values) are replaced
                GraphWrite.objects.update_or_create(**key, idx=slot, defaults=fields)
            else:  # regular writes are kept as first written
                GraphWrite.objects.get_or_create(**key, idx=slot, defaults=fields)

    def delete_thread(self, thread_id: str) -> None:
        GraphCheckpoint.objects.filter(thread_id=thread_id).delete()
        GraphWrite.objects.filter(thread_id=thread_id).delete()


_SAVER: DjangoCheckpointSaver | None = None


def saver() -> DjangoCheckpointSaver:
    global _SAVER
    if _SAVER is None:
        _SAVER = DjangoCheckpointSaver()
    return _SAVER
