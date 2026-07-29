import asyncio
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.domain.dsl import ApplicationDSL, NodeType
from app.models import ApprovalTask, Environment, Run, WorkflowVersion
from app.services.approval_assignment import resolve_assignment
from app.services.compiler import compile_workflow
from app.services.event_broker import event_broker
from app.services.security import mask_sensitive


import asyncio
import logging
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal
from app.domain.dsl import ApplicationDSL, NodeType
from app.models import ApprovalTask, Environment, Run, WorkflowVersion
from app.services.approval_assignment import resolve_assignment
from app.services.compiler import compile_workflow
from app.services.event_broker import event_broker
from app.services.security import mask_sensitive

logger = logging.getLogger("yenz.runtime")


class RuntimeManager:
    def __init__(self) -> None:
        self.checkpointer: Optional[Any] = None
        self._checkpoint_context: Optional[AbstractAsyncContextManager[Any]] = None
        self._tasks: Dict[str, asyncio.Task[None]] = {}

    async def start(self) -> None:
        settings = get_settings()
        context: Optional[AbstractAsyncContextManager[Any]] = None
        if settings.database_url.startswith("postgresql"):
            # Shared Postgres checkpoints keep approval interrupts resumable
            # across multiple API instances; SQLite files cannot.
            try:
                from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

                conn_string = settings.database_url.replace(
                    "postgresql+psycopg://", "postgresql://"
                )
                context = AsyncPostgresSaver.from_conn_string(conn_string)
                self.checkpointer = await context.__aenter__()
                await self.checkpointer.setup()
                logger.info("LangGraph checkpoints: Postgres (multi-instance safe)")
            except Exception:
                logger.exception(
                    "Postgres checkpoint unavailable; falling back to local SQLite. "
                    "Runs cannot resume across instances in this state."
                )
                if context is not None:
                    try:
                        await context.__aexit__(None, None, None)
                    except Exception:
                        pass
                context = None
                self.checkpointer = None
        if self.checkpointer is None:
            storage = Path(settings.storage_dir)
            storage.mkdir(parents=True, exist_ok=True)
            context = AsyncSqliteSaver.from_conn_string(
                str(storage / "langgraph-checkpoints.sqlite")
            )
            self.checkpointer = await context.__aenter__()
            await self.checkpointer.setup()
            if not settings.database_url.startswith("sqlite"):
                logger.warning(
                    "Using local SQLite checkpoints: suitable for single-instance only"
                )
        self._checkpoint_context = context
        await event_broker.start()

    async def close(self) -> None:
        for task in self._tasks.values():
            if not task.done():
                task.cancel()
        await event_broker.close()
        if self._checkpoint_context:
            await self._checkpoint_context.__aexit__(None, None, None)

    def schedule_start(self, run_id: str) -> None:
        self._schedule(run_id, "start", None)

    def schedule_resume(self, run_id: str, decision: Optional[Dict[str, Any]] = None) -> None:
        self._schedule(run_id, "approval" if decision else "failure", decision)

    def _schedule(self, run_id: str, mode: str, decision: Optional[Dict[str, Any]]) -> None:
        existing = self._tasks.get(run_id)
        if existing and not existing.done():
            raise ValueError("运行任务正在执行")
        self._tasks[run_id] = asyncio.create_task(
            self._invoke(run_id, mode=mode, decision=decision),
            name=f"yenz-run-{run_id}",
        )

    async def cancel(self, run_id: str) -> None:
        task = self._tasks.get(run_id)
        if task and not task.done():
            task.cancel()
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if run:
                run.status = "CANCELLED"
                run.finished_at = datetime.now(timezone.utc)
                db.commit()
        await event_broker.publish(run_id, {"type": "run.cancelled", "status": "CANCELLED"})

    async def _invoke(
        self,
        run_id: str,
        *,
        mode: str,
        decision: Optional[Dict[str, Any]],
    ) -> None:
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if not run:
                return
            version = db.get(WorkflowVersion, run.version_id)
            if not version:
                run.status = "FAILED"
                run.error = "运行绑定的工作流版本不存在"
                db.commit()
                return
            dsl = ApplicationDSL.model_validate(version.dsl)
            run.status = "RUNNING"
            if not run.started_at:
                run.started_at = datetime.now(timezone.utc)
            run.error = None
            db.commit()
            environment = (
                db.get(Environment, run.environment_id) if run.environment_id else None
            )
            initial_input = {
                **run.input_data,
                **(environment.variables or {} if environment else {}),
                **(
                    {
                        "_environment": {
                            "id": environment.id,
                            "name": environment.name,
                            "display_name": environment.display_name,
                        }
                    }
                    if environment
                    else {}
                ),
            }

        await event_broker.publish(
            run_id, {"type": "run.started", "status": "RUNNING", "mode": mode}
        )
        graph = compile_workflow(dsl, run_id, event_broker, self.checkpointer)
        config = {
            "configurable": {"thread_id": run_id},
            "recursion_limit": 100,
        }
        try:
            if mode == "start":
                result = await graph.ainvoke(
                    {"run_id": run_id, "input": initial_input, "data": initial_input},
                    config=config,
                )
            elif mode == "approval":
                result = await graph.ainvoke(Command(resume=decision), config=config)
            else:
                result = await graph.ainvoke(None, config=config)

            snapshot = await graph.aget_state(config)
            interrupts = [
                item
                for task in getattr(snapshot, "tasks", ())
                for item in getattr(task, "interrupts", ())
            ]
            if not interrupts and isinstance(result, dict):
                interrupts = list(result.get("__interrupt__", []))
            if interrupts:
                await self._mark_waiting(run_id, dsl, result, interrupts)
                return
            output = (
                result.get("output")
                if isinstance(result, dict) and "output" in result
                else result.get("data", result)
                if isinstance(result, dict)
                else result
            )
            with SessionLocal() as db:
                run = db.get(Run, run_id)
                if run and run.status != "CANCELLED":
                    run.status = "SUCCEEDED"
                    run.output_data = {"result": mask_sensitive(output)}
                    run.state_data = mask_sensitive(result)
                    run.current_node_id = None
                    run.finished_at = datetime.now(timezone.utc)
                    db.commit()
            await event_broker.publish(
                run_id,
                {
                    "type": "run.completed",
                    "status": "SUCCEEDED",
                    "output": mask_sensitive(output),
                },
            )
        except asyncio.CancelledError:
            with SessionLocal() as db:
                run = db.get(Run, run_id)
                if run and run.status != "CANCELLED":
                    run.status = "CANCELLED"
                    run.finished_at = datetime.now(timezone.utc)
                    db.commit()
            await event_broker.publish(run_id, {"type": "run.cancelled", "status": "CANCELLED"})
        except Exception as exc:
            message = str(mask_sensitive(str(exc)))
            with SessionLocal() as db:
                run = db.get(Run, run_id)
                if run:
                    run.status = "FAILED"
                    run.error = message[:4000]
                    run.finished_at = datetime.now(timezone.utc)
                    db.commit()
            await event_broker.publish(
                run_id,
                {"type": "run.failed", "status": "FAILED", "error": message},
            )

    async def _mark_waiting(
        self,
        run_id: str,
        dsl: ApplicationDSL,
        result: Dict[str, Any],
        interrupts: Any,
    ) -> None:
        with SessionLocal() as db:
            run = db.get(Run, run_id)
            if not run:
                return
            node_id = run.current_node_id or next(
                (node.id for node in dsl.workflow.nodes if node.type == NodeType.HUMAN_APPROVAL),
                "approval",
            )
            node = next((item for item in dsl.workflow.nodes if item.id == node_id), None)
            value: Dict[str, Any] = {}
            first = interrupts[0] if interrupts else None
            if first is not None:
                raw_value = getattr(first, "value", None)
                if isinstance(raw_value, dict):
                    value = raw_value
            pending = db.scalar(
                select(ApprovalTask).where(
                    ApprovalTask.run_id == run_id,
                    ApprovalTask.node_id == node_id,
                    ApprovalTask.status == "PENDING",
                )
            )
            if not pending:
                timeout_hours = max(
                    1,
                    min(
                        int(node.config.get("timeout_hours", 72)) if node else 72,
                        8760,
                    ),
                )
                assignment_type, assigned_user_id, assigned_role = resolve_assignment(
                    db,
                    node,
                    run.workspace_id,
                    run.input_data,
                ) if node else ("ROLE", None, "EDITOR")
                created_at = datetime.now(timezone.utc)
                pending = ApprovalTask(
                    run_id=run_id,
                    node_id=node_id,
                    workspace_id=run.workspace_id,
                    status="PENDING",
                    title=value.get("title") or (node.name if node else "人工审批"),
                    context=mask_sensitive(
                        value.get("context") or result.get("data", {})
                        if isinstance(result, dict)
                        else {}
                    ),
                    risk_summary=value.get("risk_summary")
                    or (node.config.get("risk_summary", "") if node else ""),
                    output_key=value.get("output_key"),
                    original_output=mask_sensitive(value.get("original_output")),
                    assignment_type=assignment_type,
                    assigned_user_id=assigned_user_id,
                    assigned_role=assigned_role,
                    timeout_hours=timeout_hours,
                    due_at=created_at + timedelta(hours=timeout_hours),
                    overdue_at=created_at + timedelta(hours=timeout_hours * 2),
                )
                db.add(pending)
            run.status = "WAITING_APPROVAL"
            run.state_data = mask_sensitive(result)
            db.commit()
            approval_id = pending.id
        await event_broker.publish(
            run_id,
            {
                "type": "run.waiting_approval",
                "status": "WAITING_APPROVAL",
                "approval_id": approval_id,
                "node_id": node_id,
            },
        )


runtime_manager = RuntimeManager()
