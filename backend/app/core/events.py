"""Real-time activity event bus (Redis pub/sub, with in-process fallback) and audit helpers."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

import redis
import redis.asyncio as aioredis
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditLog, Notification

log = logging.getLogger(__name__)
CHANNEL = "aieo:events"
_settings = get_settings()
_sync_client: redis.Redis | None = None
_local_subscribers: set[asyncio.Queue] = set()


def _redis() -> redis.Redis | None:
    global _sync_client
    if _sync_client is None:
        try:
            c = redis.Redis.from_url(_settings.redis_url, socket_connect_timeout=1)
            c.ping()
            _sync_client = c
        except Exception:  # noqa: BLE001
            return None
    return _sync_client


def publish(kind: str, **data: Any) -> None:
    """Publish an activity event. Never raises."""
    event = {"kind": kind, "at": datetime.now(timezone.utc).isoformat(), **data}
    payload = json.dumps(event, default=str)
    client = _redis()
    if client is not None:
        try:
            client.publish(CHANNEL, payload)
            return
        except Exception:  # noqa: BLE001
            log.debug("redis publish failed; using local fanout")
    for q in list(_local_subscribers):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass


async def subscribe():
    """Async generator of JSON event strings."""
    try:
        client = aioredis.from_url(_settings.redis_url, socket_connect_timeout=1)
        pubsub = client.pubsub()
        await pubsub.subscribe(CHANNEL)
        try:
            while True:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15)
                if msg is None:
                    yield None  # heartbeat opportunity
                    continue
                data = msg["data"]
                yield data.decode() if isinstance(data, bytes) else data
        finally:
            await pubsub.unsubscribe(CHANNEL)
            await client.aclose()
    except (OSError, aioredis.ConnectionError):
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        _local_subscribers.add(q)
        try:
            while True:
                try:
                    yield await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield None
        finally:
            _local_subscribers.discard(q)


def audit(
    db: Session,
    actor_type: str,
    actor_id: str,
    action: str,
    target_type: str | None = None,
    target_id: str | int | None = None,
    ip: str | None = None,
    **details: Any,
) -> None:
    db.add(
        AuditLog(
            actor_type=actor_type,
            actor_id=str(actor_id),
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            details=json.loads(json.dumps(details, default=str)),
            ip=ip,
        )
    )


def notify(
    db: Session, kind: str, title: str, body: str = "", link: str | None = None, severity: str = "info"
) -> Notification:
    n = Notification(kind=kind, title=title[:300], body=body, link=link, severity=severity)
    db.add(n)
    db.flush()
    publish("notification", id=n.id, title=n.title, severity=severity, link=link)
    return n
