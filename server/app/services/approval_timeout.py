from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Dict

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import ApprovalTask
from app.services.audit import audit

# Stable key for the Postgres advisory lock guarding the timeout scanner.
ADVISORY_LOCK_KEY = 728_301_001


def try_acquire_scan_lock(db: Session) -> bool:
    """Postgres advisory lock so only one instance runs the timeout scan.

    Returns True on non-Postgres databases (single-instance deployments).
    """
    if not get_settings().database_url.startswith("postgresql"):
        return True
    acquired = db.execute(
        text("SELECT pg_try_advisory_lock(:key)"), {"key": ADVISORY_LOCK_KEY}
    ).scalar()
    return bool(acquired)


def release_scan_lock(db: Session) -> None:
    if get_settings().database_url.startswith("postgresql"):
        db.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": ADVISORY_LOCK_KEY})


def process_approval_timeouts(
    db: Session, now: datetime | None = None
) -> Dict[str, int]:
    current = _aware(now or datetime.now(timezone.utc))
    reminded = 0
    overdue = 0
    tasks = list(
        db.scalars(
            select(ApprovalTask).where(ApprovalTask.status == "PENDING")
        )
    )
    for task in tasks:
        due_at = _aware(task.due_at) if task.due_at else None
        overdue_at = _aware(task.overdue_at) if task.overdue_at else None
        if due_at and current >= due_at and not task.reminder_sent_at:
            task.reminder_sent_at = current
            reminded += 1
            audit(
                db,
                "approval.reminder",
                "approval_task",
                workspace_id=task.workspace_id,
                resource_id=task.id,
                detail={
                    "run_id": task.run_id,
                    "due_at": due_at.isoformat(),
                    "channel": "IN_APP",
                },
            )
        if overdue_at and current >= overdue_at and not task.overdue_marked_at:
            task.overdue_marked_at = current
            overdue += 1
            audit(
                db,
                "approval.overdue",
                "approval_task",
                workspace_id=task.workspace_id,
                resource_id=task.id,
                detail={
                    "run_id": task.run_id,
                    "overdue_at": overdue_at.isoformat(),
                },
            )
    if reminded or overdue:
        db.commit()
    return {"reminded": reminded, "overdue": overdue}


class ApprovalTimeoutManager:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(
            self._run(), name="yenz-approval-timeouts"
        )

    async def close(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        while True:
            try:
                with SessionLocal() as db:
                    if try_acquire_scan_lock(db):
                        try:
                            process_approval_timeouts(db)
                        finally:
                            release_scan_lock(db)
            except Exception:
                # The API remains available if a transient database error occurs;
                # the next interval retries the deterministic scan.
                pass
            await asyncio.sleep(60)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


approval_timeout_manager = ApprovalTimeoutManager()
