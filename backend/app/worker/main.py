"""Standalone Sabzi Wala background worker process (`06` §11, `04` §4.5–4.6).

Runs as a single logical process guarded by an OS-level non-blocking file lock
(`fcntl.flock` on POSIX, `msvcrt.locking` on Windows) and connects strictly as
`sabziwala_api_role` under `READ COMMITTED`.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory
from app.worker.timers import run_timer_poll_cycle

if os.name == "nt":
    import msvcrt
else:
    import fcntl

logger = logging.getLogger(__name__)


class WorkerLockError(RuntimeError):
    """Raised when the single-worker lockfile is already held by another process."""


def default_lockfile_path() -> Path:
    """Return platform default lockfile path (`/tmp/sabziwala_worker.lock` on POSIX)."""
    if os.name == "nt":
        return Path(tempfile.gettempdir()) / "sabziwala_worker.lock"
    return Path("/tmp/sabziwala_worker.lock")


class WorkerLock:
    """OS-level non-blocking exclusive lockfile guard."""

    def __init__(self, path: Path, handle: IO[bytes]) -> None:
        self.path = path
        self._handle: IO[bytes] | None = handle

    def release(self) -> None:
        """Release the OS file lock and close the underlying file descriptor."""
        handle = self._handle
        if handle is None:
            return
        self._handle = None
        try:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                handle.close()
            except OSError:
                pass

    def __enter__(self) -> WorkerLock:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


def acquire_worker_lock(path: str | Path | None = None) -> WorkerLock:
    """Acquire a non-blocking exclusive lock on the worker lockfile or raise `WorkerLockError`."""
    lock_path = Path(path) if path is not None else default_lockfile_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    handle = open(lock_path, "a+b")
    try:
        if os.name == "nt":
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"1")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        try:
            handle.close()
        except OSError:
            pass
        raise WorkerLockError(
            f"Sabzi Wala worker lockfile is already held: {lock_path}"
        ) from exc

    return WorkerLock(path=lock_path, handle=handle)


def _install_signal_handlers(shutdown_event: asyncio.Event) -> list[tuple[str, int, Any]]:
    """Register SIGINT/SIGTERM handlers that set `shutdown_event`."""
    registered: list[tuple[str, int, Any]] = []

    def _on_signal(signum: int, _frame: Any) -> None:
        logger.info("Worker received signal %s; initiating graceful shutdown.", signum)
        shutdown_event.set()

    loop: asyncio.AbstractEventLoop | None = None
    if os.name != "nt":
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

    for sig in (signal.SIGINT, signal.SIGTERM):
        if loop is not None:
            try:
                loop.add_signal_handler(sig, shutdown_event.set)
                registered.append(("loop", sig, loop))
                continue
            except (NotImplementedError, RuntimeError, ValueError, OSError):
                pass
        try:
            prev = signal.getsignal(sig)
            signal.signal(sig, _on_signal)
            registered.append(("signal", sig, prev))
        except (ValueError, OSError, AttributeError):
            # Signal registration is unavailable outside the main thread or on some platforms
            pass
    return registered


def _restore_signal_handlers(registered: list[tuple[str, int, Any]]) -> None:
    for kind, sig, target in registered:
        try:
            if kind == "loop":
                target.remove_signal_handler(sig)
            else:
                signal.signal(sig, target)
        except (ValueError, OSError, AttributeError, RuntimeError):
            pass


async def run_worker(
    *,
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    lockfile_path: str | Path | None = None,
    poll_seconds: float | None = None,
    batch_size: int | None = None,
    now_fn: Callable[[], datetime] | None = None,
    shutdown_event: asyncio.Event | None = None,
    max_cycles: int | None = None,
) -> int:
    """Run the standalone scheduled-timer polling loop until shutdown or `max_cycles`."""
    active_settings = settings or get_settings()
    resolved_lock_path = lockfile_path if lockfile_path is not None else active_settings.WORKER_LOCKFILE_PATH
    resolved_poll = poll_seconds if poll_seconds is not None else active_settings.WORKER_TIMER_POLL_SECONDS
    resolved_batch = batch_size if batch_size is not None else active_settings.WORKER_TIMER_BATCH_SIZE

    worker_lock = acquire_worker_lock(resolved_lock_path)
    owned_engine: AsyncEngine | None = None
    active_factory = session_factory

    if active_factory is None:
        owned_engine = create_db_engine(active_settings)
        active_factory = create_session_factory(owned_engine)

    stop_event = shutdown_event if shutdown_event is not None else asyncio.Event()
    installed_signals = _install_signal_handlers(stop_event) if shutdown_event is None else []

    cycles = 0
    try:
        logger.info(
            "Sabzi Wala timer worker started (lockfile=%s, poll_seconds=%s, batch_size=%s).",
            worker_lock.path,
            resolved_poll,
            resolved_batch,
        )
        while not stop_event.is_set():
            try:
                await run_timer_poll_cycle(
                    active_factory,
                    batch_size=resolved_batch,
                    now_fn=now_fn,
                )
            except Exception:
                logger.exception("WORKER_POLL_CYCLE_ERROR")
            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                break
            if resolved_poll <= 0:
                continue
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=resolved_poll)
            except asyncio.TimeoutError:
                pass
    finally:
        _restore_signal_handlers(installed_signals)
        if owned_engine is not None:
            await owned_engine.dispose()
        worker_lock.release()
        logger.info("Sabzi Wala timer worker stopped cleanly after %s cycle(s).", cycles)

    return cycles


def main() -> None:
    """Process entrypoint for `python -m app.worker`."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        asyncio.run(run_worker())
    except WorkerLockError as exc:
        logger.error("%s", exc)
        sys.exit(1)
    except KeyboardInterrupt:
        pass
