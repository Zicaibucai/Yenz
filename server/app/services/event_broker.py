import asyncio
import json
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any, DefaultDict, Dict, Optional, Set

import redis.asyncio as redis

from app.config import get_settings


class EventBroker:
    def __init__(self) -> None:
        self._subscribers: DefaultDict[str, Set[asyncio.Queue[Dict[str, Any]]]] = defaultdict(set)
        self._redis: Optional[redis.Redis] = None

    async def start(self) -> None:
        try:
            client = redis.from_url(get_settings().redis_url, decode_responses=True)
            await asyncio.wait_for(client.ping(), timeout=0.5)
            self._redis = client
        except Exception:
            self._redis = None

    async def close(self) -> None:
        if self._redis:
            await self._redis.aclose()

    async def publish(self, run_id: str, event: Dict[str, Any]) -> None:
        event = {"run_id": run_id, **event}
        for queue in list(self._subscribers[run_id]):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                _ = queue.get_nowait()
                queue.put_nowait(event)
        if self._redis:
            try:
                await self._redis.publish(f"yenz:run:{run_id}", json.dumps(event, default=str))
                if "status" in event:
                    await self._redis.setex(
                        f"yenz:run:{run_id}:status", 86400, str(event["status"])
                    )
            except Exception:
                self._redis = None

    async def subscribe(self, run_id: str) -> AsyncIterator[Dict[str, Any]]:
        queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._subscribers[run_id].add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self._subscribers[run_id].discard(queue)


event_broker = EventBroker()
