"""Configuration for the OpenWakePC self-hosted E2EE Relay Server (Protocol v2)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(slots=True)
class RelayConfig:
    """Runtime settings for the self-hosted E2EE relay server."""

    host: str = "0.0.0.0"
    port: int = 9877
    public_url: str = ""
    default_timeout_sec: float = 15.0
    max_timeout_sec: float = 60.0
    max_body_bytes: int = 4 * 1024 * 1024  # 4 MiB
    heartbeat_interval_sec: float = 30.0
    push_storage_path: str = ""

    @classmethod
    def from_env(cls) -> "RelayConfig":
        """Load configuration from OPENWAKEPC_RELAY_* environment variables."""
        return cls(
            host=os.environ.get("OPENWAKEPC_RELAY_HOST", "0.0.0.0"),
            port=int(os.environ.get("OPENWAKEPC_RELAY_PORT", "9877")),
            public_url=os.environ.get("OPENWAKEPC_RELAY_PUBLIC_URL", "").rstrip("/"),
            default_timeout_sec=float(os.environ.get("OPENWAKEPC_RELAY_DEFAULT_TIMEOUT", "15")),
            max_timeout_sec=float(os.environ.get("OPENWAKEPC_RELAY_MAX_TIMEOUT", "60")),
            max_body_bytes=int(os.environ.get("OPENWAKEPC_RELAY_MAX_BODY_BYTES", str(4 * 1024 * 1024))),
            heartbeat_interval_sec=float(os.environ.get("OPENWAKEPC_RELAY_HEARTBEAT", "30")),
            push_storage_path=os.environ.get("OPENWAKEPC_RELAY_PUSH_STORE", ""),
        )
