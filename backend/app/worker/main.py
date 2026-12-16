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
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import IO, Any

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.db import create_db_engine, create_session_factory
from app.worker.fcm import FCMHttpV1Sender, FCMSender
from app.worker.monitors import run_monitor_sweep_cycle
from app.worker.outbox import run_outbox_poll_cycle
from app.worker.reconciliation import ReconciliationCursor, run_reconciliation_batch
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
    outbox_poll_seconds: float | None = None,
    outbox_batch_size: int | None = None,
    monitor_poll_seconds: float | None = None,
    reconcile_poll_seconds: float | None = None,
    reconcile_batch_size: int | None = None,
    fcm_sender: FCMSender | None = None,
    reconcile_http_client: httpx.AsyncClient | None = None,
    enable_outbox: bool = True,
    enable_monitors: bool = True,
    enable_reconciliation: bool = True,
    monitor_lock_key: str | None = None,
    now_fn: Callable[[], datetime] | None = None,
    monotonic_fn: Callable[[], float] | None = None,
    shutdown_event: asyncio.Event | None = None,
    max_cycles: int | None = None,
) -> int:
    """Run the standalone sequential non-overlapping worker loop until shutdown or `max_cycles`.

    Under a single OS `WorkerLock`, executes due subsystems sequentially without overlap:
      1. Scheduled timers (`run_timer_poll_cycle`)
      2. Notification outbox + FCM dispatcher (`run_outbox_poll_cycle`)
      3. 60s maintenance: flag monitors (`run_monitor_sweep_cycle`) and keyset
         anonymization reconciliation (`run_reconciliation_batch` with process-local cursor).
    """
    active_settings = settings or get_settings()
    resolved_lock_path = (
        lockfile_path if lockfile_path is not None else active_settings.WORKER_LOCKFILE_PATH
    )
    resolved_timer_poll = (
        poll_seconds if poll_seconds is not None else active_settings.WORKER_TIMER_POLL_SECONDS
    )
    resolved_timer_batch = (
        batch_size if batch_size is not None else active_settings.WORKER_TIMER_BATCH_SIZE
    )
    resolved_outbox_poll = (
        outbox_poll_seconds
        if outbox_poll_seconds is not None
        else active_settings.WORKER_OUTBOX_POLL_SECONDS
    )
    resolved_outbox_batch = (
        outbox_batch_size
        if outbox_batch_size is not None
        else active_settings.WORKER_OUTBOX_BATCH_SIZE
    )
    resolved_monitor_poll = (
        monitor_poll_seconds
        if monitor_poll_seconds is not None
        else active_settings.WORKER_MONITOR_POLL_SECONDS
    )
    resolved_reconcile_poll = (
        reconcile_poll_seconds
        if reconcile_poll_seconds is not None
        else active_settings.WORKER_RECONCILE_POLL_SECONDS
    )
    resolved_reconcile_batch = (
        reconcile_batch_size
        if reconcile_batch_size is not None
        else active_settings.WORKER_RECONCILE_BATCH_SIZE
    )

    worker_lock = acquire_worker_lock(resolved_lock_path)
    owned_engine: AsyncEngine | None = None
    owned_fcm_sender: FCMHttpV1Sender | None = None
    installed_signals: list[tuple[str, int, Any]] = []
    cycles = 0

    try:
        active_factory = session_factory
        if active_factory is None:
            owned_engine = create_db_engine(active_settings)
            active_factory = create_session_factory(owned_engine)

        active_sender: FCMSender
        if fcm_sender is not None:
            active_sender = fcm_sender
        else:
            owned_fcm_sender = FCMHttpV1Sender(
                project_id=active_settings.FCM_PROJECT_ID,
                credentials_path=active_settings.GOOGLE_APPLICATION_CREDENTIALS,
            )
            active_sender = owned_fcm_sender

        # Process-local cursor: always starts at (-infinity, ZERO_UUID) on startup/restart
        reconcile_cursor = ReconciliationCursor()

        clock = monotonic_fn or time.monotonic
        stop_event = shutdown_event if shutdown_event is not None else asyncio.Event()
        installed_signals = _install_signal_handlers(stop_event) if shutdown_event is None else []

        next_timer_at = 0.0
        next_outbox_at = 0.0
        next_monitor_at = 0.0
        next_reconcile_at = 0.0

        logger.info(
            "Sabzi Wala worker started (lockfile=%s, timer_poll=%ss, outbox_poll=%ss, monitor_poll=%ss, reconcile_poll=%ss).",
            worker_lock.path,
            resolved_timer_poll,
            resolved_outbox_poll,
            resolved_monitor_poll,
            resolved_reconcile_poll,
        )
        while not stop_event.is_set():
            now_mono = clock()

            # 1. Scheduled timers
            if now_mono >= next_timer_at:
                try:
                    await run_timer_poll_cycle(
                        active_factory,
                        batch_size=resolved_timer_batch,
                        now_fn=now_fn,
                    )
                except Exception:
                    logger.exception("WORKER_POLL_CYCLE_ERROR")
                next_timer_at = clock() + max(0.0, resolved_timer_poll)

            # 2. Notification outbox + FCM (strictly sequential, non-overlapping)
            if enable_outbox and clock() >= next_outbox_at and not stop_event.is_set():
                try:
                    await run_outbox_poll_cycle(
                        active_factory,
                        sender=active_sender,
                        batch_size=resolved_outbox_batch,
                        now_fn=now_fn,
                    )
                except Exception:
                    logger.exception("WORKER_OUTBOX_CYCLE_ERROR")
                next_outbox_at = clock() + max(0.0, resolved_outbox_poll)

            # 3. 60s Flag Monitors
            if enable_monitors and clock() >= next_monitor_at and not stop_event.is_set():
                try:
                    if monitor_lock_key is not None:
                        await run_monitor_sweep_cycle(
                            active_factory,
                            now_fn=now_fn,
                            lock_key=monitor_lock_key,
                        )
                    else:
                        await run_monitor_sweep_cycle(
                            active_factory,
                            now_fn=now_fn,
                        )
                except Exception:
                    logger.exception("WORKER_MONITOR_CYCLE_ERROR")
                next_monitor_at = clock() + max(0.0, resolved_monitor_poll)

            # 4. 60s Anonymization Reconciliation
            if enable_reconciliation and clock() >= next_reconcile_at and not stop_event.is_set():
                try:
                    await run_reconciliation_batch(
                        active_factory,
                        cursor=reconcile_cursor,
                        settings=active_settings,
                        batch_size=resolved_reconcile_batch,
                        http_client=reconcile_http_client,
                    )
                except Exception:
                    logger.exception("WORKER_RECONCILE_CYCLE_ERROR")
                next_reconcile_at = clock() + max(0.0, resolved_reconcile_poll)

            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                break

            due_times = [next_timer_at]
            if enable_outbox:
                due_times.append(next_outbox_at)
            if enable_monitors:
                due_times.append(next_monitor_at)
            if enable_reconciliation:
                due_times.append(next_reconcile_at)

            sleep_for = max(0.0, min(due_times) - clock())
            if sleep_for <= 0:
                continue
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=sleep_for)
            except asyncio.TimeoutError:
                pass
    finally:
        _restore_signal_handlers(installed_signals)
        if owned_fcm_sender is not None:
            await owned_fcm_sender.aclose()
        if owned_engine is not None:
            await owned_engine.dispose()
        worker_lock.release()
        logger.info("Sabzi Wala worker stopped cleanly after %s cycle(s).", cycles)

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
