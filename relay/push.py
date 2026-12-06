"""Push notification registration store and pluggable APNs dispatcher for OpenWakePC Relay v2."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

logger = logging.getLogger("openwakepc.relay.push")


@dataclass(slots=True)
class PushSubscription:
    """Registered APNs subscription for an OpenWakePC node channel."""

    node_id: str
    channel_token: str
    apns_token: str
    label: str
    env: str  # "production" | "development"
    enabled: bool = True
    events: list[str] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)


class PushNotifier(Protocol):
    """Protocol for sending APNs notifications (pluggable for self-hosters)."""

    async def notify(
        self,
        subscription: PushSubscription,
        event: str,
        payload: dict[str, Any],
    ) -> bool:
        ...


class LoggingPushNotifier:
    """Default zero-dependency notifier that records events locally without Apple credentials."""

    def __init__(self) -> None:
        self.sent_events: list[dict[str, Any]] = []

    async def notify(
        self,
        subscription: PushSubscription,
        event: str,
        payload: dict[str, Any],
    ) -> bool:
        record = {
            "node_id": subscription.node_id,
            "label": subscription.label,
            "env": subscription.env,
            "event": event,
            "payload": payload,
            "epoch": time.time(),
        }
        self.sent_events.append(record)
        logger.info(
            "Push event=%s node=%s label=%s env=%s",
            event,
            subscription.node_id,
            subscription.label,
            subscription.env,
        )
        return True


class PushRegistry:
    """In-memory (optionally JSON-persisted) registry of push subscriptions keyed by node_id."""

    def __init__(self, storage_path: str = "") -> None:
        self._storage_path = Path(storage_path) if storage_path else None
        self._subscriptions: dict[str, dict[str, PushSubscription]] = {}
        if self._storage_path and self._storage_path.exists():
            self._load()

    def register(self, sub: PushSubscription) -> None:
        """Add, update, or disable a push subscription."""
        channel = self._subscriptions.setdefault(sub.node_id, {})
        if sub.enabled:
            channel[sub.apns_token] = sub
        else:
            channel.pop(sub.apns_token, None)
            if not channel:
                self._subscriptions.pop(sub.node_id, None)
        self._save()

    def get_for_node(self, node_id: str) -> list[PushSubscription]:
        """Return all enabled subscriptions for a given node_id."""
        channel = self._subscriptions.get(node_id, {})
        return [sub for sub in channel.values() if sub.enabled]

    def get_known_channel_token(self, node_id: str) -> str | None:
        """Return any existing channel token stored for this node_id."""
        channel = self._subscriptions.get(node_id, {})
        for sub in channel.values():
            return sub.channel_token
        return None

    def _save(self) -> None:
        if not self._storage_path:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = {
            node: {tok: asdict(sub) for tok, sub in subs.items()}
            for node, subs in self._subscriptions.items()
        }
        self._storage_path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")

    def _load(self) -> None:
        if not self._storage_path:
            return
        try:
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
            for node, subs in raw.items():
                self._subscriptions[node] = {
                    tok: PushSubscription(**data) for tok, data in subs.items()
                }
        except Exception as exc:
            logger.warning("Failed to load push store %s: %s", self._storage_path, exc)
