"""
Persistent E2EE WebSocket Relay Client for the OpenWakePC Desktop Agent (Protocol v2).

Connects to self-hosted OpenWakePC Relay (`/v2/tunnel/<nodeId>`):
1. Receives `{"kind": "auth_challenge", "nonce": "..."}`
2. Replies  `{"kind": "auth_response", "token": "<channelToken>", "signature": "<challengeSignature>"}`
3. Receives `{"kind": "auth_ok", "node": "<nodeId>"}`
4. Handles  `{"kind": "rpc", "reqId": id, "packet": <Packet>}` -> `{"kind": "rpc_reply", "reqId": id, "packet": <Packet>}`
5. Sends events `{"kind": "event", "name": "idle", "hours": N}` and heartbeats `{"kind": "heartbeat"}`.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Awaitable, Callable

import aiohttp

from common.crypto import (
    RelayCryptoError,
    compute_challenge_signature,
    compute_channel_token,
    decode_rpc_payload,
    open_packet,
    seal_packet,
)

from .config import AgentConfig

logger = logging.getLogger("openwakepc.agent.relay_client")

CommandHandler = Callable[[str, dict[str, str]], Awaitable[dict[str, Any]]]


class AgentRelayClient:
    """Maintains an auto-reconnecting E2EE WebSocket tunnel to a user's self-hosted relay."""

    def __init__(
        self,
        config: AgentConfig,
        command_handler: CommandHandler,
    ) -> None:
        self.config = config
        self.command_handler = command_handler
        self._task: asyncio.Task[None] | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._stop_event = asyncio.Event()
        self.connected_event = asyncio.Event()

    async def resolve_relay_url(self, session: aiohttp.ClientSession) -> str:
        if self.config.relay_url:
            return self.config.relay_url.rstrip("/")
        if self.config.relay_discovery_url:
            async with session.get(
                self.config.relay_discovery_url,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                resp.raise_for_status()
                payload = await resp.json()
                url = str(payload.get("relayUrl") or "").rstrip("/")
                if url:
                    return url
        return ""

    def start(self) -> None:
        if not self.config.relay_url and not self.config.relay_discovery_url:
            logger.info("No self-hosted relay configured; running in LAN-only mode")
            return
        self._stop_event.clear()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self.connected_event.clear()

    async def send_idle_event(self, idle_hours: int) -> None:
        """Notify relay that this PC has been idle for `idle_hours`."""
        if self._ws is not None and not self._ws.closed:
            await self._ws.send_json({"kind": "event", "name": "idle", "hours": idle_hours})

    async def _run_loop(self) -> None:
        backoff = 1.0
        async with aiohttp.ClientSession() as session:
            while not self._stop_event.is_set():
                try:
                    base_url = await self.resolve_relay_url(session)
                    if not base_url:
                        await asyncio.sleep(5.0)
                        continue
                    ws_url = _http_to_ws_url(base_url) + f"/v2/tunnel/{self.config.device_id}"
                    channel_token = compute_channel_token(self.config.token, self.config.device_id)

                    async with session.ws_connect(ws_url, heartbeat=30.0) as ws:
                        self._ws = ws

                        challenge = await ws.receive_json(timeout=10.0)
                        if challenge.get("kind") != "auth_challenge" or not isinstance(challenge.get("nonce"), str):
                            raise ConnectionRefusedError(f"Expected auth_challenge frame, got: {challenge}")

                        signature = compute_challenge_signature(
                            self.config.token,
                            self.config.device_id,
                            challenge["nonce"],
                        )
                        await ws.send_json(
                            {
                                "kind": "auth_response",
                                "token": channel_token,
                                "signature": signature,
                            }
                        )

                        ack = await ws.receive_json(timeout=10.0)
                        if ack.get("kind") != "auth_ok":
                            raise ConnectionRefusedError(f"Expected auth_ok frame, got: {ack}")

                        backoff = 1.0
                        self.connected_event.set()
                        logger.info("Self-hosted relay online (%s as %s)", base_url, self.config.device_id)

                        async for msg in ws:
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                await self._handle_ws_message(ws, msg.data)
                            elif msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR):
                                break
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.warning("Relay tunnel disconnected (%s); retrying in %.1fs", exc, backoff)
                finally:
                    self.connected_event.clear()
                    self._ws = None

                if not self._stop_event.is_set():
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)

    async def _handle_ws_message(
        self,
        ws: aiohttp.ClientWebSocketResponse,
        raw_data: str,
    ) -> None:
        try:
            frame = json.loads(raw_data)
        except Exception:
            return
        if frame.get("kind") != "rpc":
            return

        req_id = str(frame.get("reqId") or "")
        packet = frame.get("packet")
        try:
            plaintext = open_packet(packet, self.config.token, self.config.device_id)
            route, params = decode_rpc_payload(plaintext)
            if ".." in route or "//" in route:
                result: dict[str, Any] = {"success": False, "message": "bad_route"}
            else:
                result = await self.command_handler(route, params)
        except RelayCryptoError as exc:
            result = {"success": False, "message": f"E2EE error: {exc}"}
        except Exception as exc:
            logger.exception("Relay RPC dispatch error")
            result = {"success": False, "message": str(exc)}

        reply_bytes = json.dumps(result, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        resp_packet = seal_packet(
            reply_bytes,
            self.config.token,
            self.config.device_id,
            msg_id=req_id or None,
        )
        await ws.send_json({"kind": "rpc_reply", "reqId": req_id, "packet": resp_packet})


def _http_to_ws_url(url: str) -> str:
    if url.startswith("https://"):
        return "wss://" + url[len("https://") :]
    if url.startswith("http://"):
        return "ws://" + url[len("http://") :]
    return url
