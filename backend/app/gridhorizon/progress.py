"""What running work says about itself, for the window that waits for it.

The code at work calls ``step`` and ``log`` where there is something to tell. It need not know
whether anybody follows; without a listener nothing is kept.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from time import monotonic
from typing import Literal, Optional

Level = Literal["", "warning", "error"]
_KEPT = 8  # finished runs that can still be read


class _Run:
    def __init__(self) -> None:
        self.start, self.step, self.lines = monotonic(), "", []

    def add(self, text: str, level: Level = "") -> None:
        self.lines.append({"step": self.step, "at": round((monotonic() - self.start) * 1000), "text": text, "level": level})


_current: ContextVar[Optional[_Run]] = ContextVar("run", default=None)


def step(name: str) -> None:
    """The next part of the work begins."""
    if run := _current.get():
        run.step = name
        run.add("")


def log(text: str, level: Level = "") -> None:
    """One line for the current step; an ``error`` is what the step failed on."""
    if run := _current.get():
        run.add(text, level)


class Runs:
    def __init__(self) -> None:
        self._runs: dict[str, _Run] = {}
        self._lock = Lock()

    @contextmanager
    def follow(self, job: str) -> Iterator[None]:
        """What is said inside is kept under ``job``; without one nobody asks for it."""
        run = _Run() if job else None
        if run:
            with self._lock:
                self._runs.pop(job, None)
                self._runs[job] = run
                while len(self._runs) > _KEPT:
                    del self._runs[next(iter(self._runs))]
        before = _current.set(run)
        try:
            yield
        except Exception as error:
            log(str(getattr(error, "detail", "") or error), "error")
            raise
        finally:
            _current.reset(before)

    def since(self, job: str, after: int) -> list[dict]:
        run = self._runs.get(job)
        return run.lines[after:] if run else []
