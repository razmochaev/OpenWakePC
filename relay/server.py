"""
OpenWakePC Self-Hosted Zero-Knowledge E2EE Relay Server (Protocol v2).

Endpoints:
- GET  /v2/health                  -> liveness + connected node count + protocol ID
- GET  /v2/discovery.json          -> {"relayUrl": "<public_url>", "protocol": "openwakepc-e2ee-v2"}
- WS   /v2/tunnel/{node_id}        -> persistent tunnel for Desktop Agent (challenge-response HMAC auth)
- POST /v2/dispatch/{node_id}      -> forwards encrypted Packet to agent and awaits encrypted reply
- POST /v2/notify/{node_id}        -> registers/unregisters push notifications with channelToken proof
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
from dataclasses import dataclass, field
from typing import Any

from aiohttp import WSMsgType, web

from common.crypto import (
    PROTOCOL_NAME,
    validate_packet_structure,
    verify_constant_time,
)

from .config import RelayConfig
from .push import LoggingPushNotifier, PushNotifier, PushRegistry, PushSubscription

logger = logging.getLogger("openwakepc.relay")

NODE_ID_REGEX = re.compile(r"^[A-Za-z0-9_.:-]{4,128}$")
HEX_TOKEN_REGEX = re.compile(r"^[0-9a-fA-F]{16,256}$")


def _is_valid_digest_b64(value: Any) -> bool:
    """Ensure value is a valid Base64-encoded 32-byte HMAC-SHA256 digest."""
    if not isinstance(value, str) or not value:
        return False
    try:
        decoded = base64.b64decode(value, validate=True)
    except Exception:
        return False
    return len(decoded) == 32


RELAY_APP_KEY = web.AppKey("relay", "RelayServer")


@dataclass
class NodeTunnel:
    """Active WebSocket tunnel for a single OpenWakePC desktop node."""

    node_id: str
    channel_token: str
    ws: web.WebSocketResponse
    pending: dict[str, asyncio.Future[dict[str, Any]]] = field(default_factory=dict)


class RelayServer:
    """Stateful coordinator for connected OpenWakePC tunnels and pending E2EE RPCs."""

    def __init__(
        self,
        config: RelayConfig | None = None,
        push_notifier: PushNotifier | None = None,
    ) -> None:
        self.config = config or RelayConfig()
        self.push_registry = PushRegistry(self.config.push_storage_path)
        self.push_notifier: PushNotifier = push_notifier or LoggingPushNotifier()
        self.tunnels: dict[str, NodeTunnel] = {}

    def build_app(self) -> web.Application:
        """Create configured aiohttp web.Application."""
        app = web.Application(client_max_size=self.config.max_body_bytes)
        app[RELAY_APP_KEY] = self
        app.router.add_get("/v2/health", self.handle_health)
        app.router.add_get("/v2/discovery.json", self.handle_discovery)
        app.router.add_get("/v2/tunnel/{node_id}", self.handle_tunnel_ws)
        app.router.add_post("/v2/dispatch/{node_id}", self.handle_dispatch)
        app.router.add_post("/v2/notify/{node_id}", self.handle_notify_register)
        app.on_shutdown.append(self._on_shutdown)
        return app

    async def _on_shutdown(self, _app: web.Application) -> None:
        for tunnel in list(self.tunnels.values()):
            for fut in tunnel.pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionResetError("Relay shutting down"))
            await tunnel.ws.close(code=1001, message=b"Server shutdown")
        self.tunnels.clear()

    async def handle_health(self, _request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "protocol": PROTOCOL_NAME,
                "nodes": len(self.tunnels),
            }
        )

    async def handle_discovery(self, request: web.Request) -> web.Response:
        public_url = self.config.public_url
        if not public_url:
            scheme = request.headers.get("X-Forwarded-Proto", request.scheme)
            public_url = f"{scheme}://{request.host}"
        return web.json_response(
            {
                "relayUrl": public_url.rstrip("/"),
                "protocol": PROTOCOL_NAME,
            }
        )

    async def handle_tunnel_ws(self, request: web.Request) -> web.StreamResponse:
        """
        OpenWakePC Protocol v2 WebSocket tunnel (`/v2/tunnel/{node_id}`):
        1. Server -> Agent: `{"kind": "auth_challenge", "nonce": "<b64-16B>"}`
        2. Agent  -> Server: `{"kind": "auth_response", "token": "<channelToken>", "signature": "<b64 HMAC>"}`
        3. Server -> Agent: `{"kind": "auth_ok", "node": "<node_id>"}`
        4. RPC: `{"kind": "rpc", "reqId": id, "packet": <Packet>}` <-> `{"kind": "rpc_reply", "reqId": id, "packet": <Packet>}`
        5. Heartbeat: `{"kind": "heartbeat"}` <-> `{"kind": "heartbeat_ack"}`
        6. Events: `{"kind": "event", "name": "idle", "hours": N}`
        """
        node_id = request.match_info["node_id"]
        if not NODE_ID_REGEX.match(node_id):
            return web.json_response({"success": False, "error": "invalid_node_id"}, status=400)

        ws = web.WebSocketResponse(
            heartbeat=self.config.heartbeat_interval_sec,
            max_msg_size=self.config.max_body_bytes,
        )
        await ws.prepare(request)

        nonce_raw = secrets.token_bytes(16)
        nonce = base64.b64encode(nonce_raw).decode("ascii")
        await ws.send_json({"kind": "auth_challenge", "nonce": nonce})

        try:
            reply_msg = await asyncio.wait_for(ws.receive(), timeout=10.0)
        except asyncio.TimeoutError:
            await ws.close(code=4001, message=b"Challenge timeout")
            return ws

        if reply_msg.type != WSMsgType.TEXT:
            await ws.close(code=4002, message=b"Expected auth_response frame")
            return ws

        try:
            auth_frame = json.loads(reply_msg.data)
        except Exception:
            await ws.close(code=4002, message=b"Malformed auth JSON")
            return ws

        if auth_frame.get("kind") != "auth_response":
            await ws.close(code=4002, message=b"Expected auth_response message")
            return ws

        channel_token = auth_frame.get("token", "")
        signature = auth_frame.get("signature", "")
        if not _is_valid_digest_b64(channel_token) or not _is_valid_digest_b64(signature):
            await ws.close(code=4003, message=b"Invalid channel token or signature")
            return ws

        token_raw = base64.b64decode(channel_token)
        expected_sig = base64.b64encode(hmac.new(token_raw, nonce_raw, hashlib.sha256).digest()).decode("ascii")
        if not verify_constant_time(expected_sig, signature):
            await ws.close(code=4003, message=b"bad_signature")
            return ws

        existing = self.tunnels.get(node_id)
        if existing is not None and not verify_constant_time(existing.channel_token, channel_token):
            await ws.close(code=4003, message=b"Channel ownership mismatch")
            return ws

        if existing is not None:
            for fut in existing.pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionResetError("Replaced by new agent tunnel"))
            await existing.ws.close(code=1000, message=b"Replaced by new connection")

        tunnel = NodeTunnel(node_id=node_id, channel_token=channel_token, ws=ws)
        self.tunnels[node_id] = tunnel
        await ws.send_json({"kind": "auth_ok", "node": node_id})
        logger.info("Node tunnel connected: node_id=%s", node_id)
        await self._dispatch_push_event(node_id, "pc_online", {})

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    await self._handle_agent_message(tunnel, msg.data)
                elif msg.type == WSMsgType.ERROR:
                    logger.warning("Node WS error node_id=%s: %s", node_id, ws.exception())
        finally:
            if self.tunnels.get(node_id) is tunnel:
                self.tunnels.pop(node_id, None)
                for fut in tunnel.pending.values():
                    if not fut.done():
                        fut.set_exception(ConnectionResetError("Node disconnected"))
                logger.info("Node tunnel disconnected: node_id=%s", node_id)
                await self._dispatch_push_event(node_id, "pc_offline", {})

        return ws

    async def _handle_agent_message(self, tunnel: NodeTunnel, raw_text: str) -> None:
        try:
            data = json.loads(raw_text)
        except Exception:
            logger.debug("Ignoring malformed JSON from node %s", tunnel.node_id)
            return

        kind = data.get("kind")
        if kind == "rpc_reply":
            req_id = str(data.get("reqId") or "")
            packet = data.get("packet")
            valid, _ = validate_packet_structure(packet)
            fut = tunnel.pending.pop(req_id, None)
            if fut is not None and not fut.done():
                if valid:
                    fut.set_result(packet)
                else:
                    fut.set_exception(ValueError("Agent returned malformed E2EE packet"))
        elif kind == "event":
            raw_event = str(data.get("name", ""))
            event_map = {"idle": "pc_idle", "online": "pc_online", "offline": "pc_offline"}
            event_name = event_map.get(raw_event, raw_event)
            if event_name in {"pc_idle", "pc_online", "pc_offline"}:
                extra = {k: v for k, v in data.items() if k not in {"kind", "name"}}
                if "hours" in extra and "idle_hours" not in extra:
                    extra["idle_hours"] = extra["hours"]
                await self._dispatch_push_event(tunnel.node_id, event_name, extra)
        elif kind == "heartbeat":
            await tunnel.ws.send_json({"kind": "heartbeat_ack"})

    async def handle_dispatch(self, request: web.Request) -> web.Response:
        node_id = request.match_info["node_id"]
        if not NODE_ID_REGEX.match(node_id):
            return web.json_response({"success": False, "error": "invalid_node_id"}, status=400)

        try:
            packet = await request.json()
        except Exception:
            return web.json_response({"success": False, "error": "invalid_json"}, status=400)

        valid, reason = validate_packet_structure(packet)
        if not valid:
            return web.json_response(
                {"success": False, "error": "invalid_packet", "detail": reason},
                status=400,
            )

        tunnel = self.tunnels.get(node_id)
        if tunnel is None or tunnel.ws.closed:
            return web.json_response(
                {"success": False, "error": "agent_offline"},
                status=502,
            )

        timeout_raw = request.query.get("timeout")
        timeout = self.config.default_timeout_sec
        if timeout_raw is not None:
            try:
                parsed = float(timeout_raw)
                timeout = max(1.0, min(parsed, self.config.max_timeout_sec))
            except ValueError:
                return web.json_response({"success": False, "error": "invalid_timeout"}, status=400)

        req_id = packet["msgId"]
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        tunnel.pending[req_id] = fut

        try:
            await tunnel.ws.send_json({"kind": "rpc", "reqId": req_id, "packet": packet})
            response_packet = await asyncio.wait_for(fut, timeout=timeout)
            return web.json_response(response_packet, status=200)
        except asyncio.TimeoutError:
            tunnel.pending.pop(req_id, None)
            return web.json_response({"success": False, "error": "timeout"}, status=504)
        except ConnectionResetError:
            tunnel.pending.pop(req_id, None)
            return web.json_response({"success": False, "error": "agent_offline"}, status=502)
        except ValueError as exc:
            tunnel.pending.pop(req_id, None)
            return web.json_response({"success": False, "error": str(exc)}, status=502)

    async def handle_notify_register(self, request: web.Request) -> web.Response:
        node_id = request.match_info["node_id"]
        if not NODE_ID_REGEX.match(node_id):
            return web.json_response({"success": False, "error": "invalid_node_id"}, status=400)

        try:
            body = await request.json()
        except Exception:
            return web.json_response({"success": False, "error": "invalid_json"}, status=400)

        if not isinstance(body, dict):
            return web.json_response({"success": False, "error": "invalid_body"}, status=400)

        channel_token = body.get("channelToken")
        apns_token = body.get("apnsToken")
        label = body.get("label", "")
        env = body.get("env", "production")
        enabled = body.get("enabled", True)
        events = body.get("events", [])

        if not _is_valid_digest_b64(channel_token):
            return web.json_response({"success": False, "error": "invalid_channel_token"}, status=403)
        if not isinstance(apns_token, str) or not HEX_TOKEN_REGEX.match(apns_token):
            return web.json_response({"success": False, "error": "invalid_apns_token"}, status=400)
        if env not in {"production", "development"}:
            return web.json_response({"success": False, "error": "invalid_env"}, status=400)
        if not isinstance(enabled, bool):
            return web.json_response({"success": False, "error": "invalid_enabled"}, status=400)
        if not isinstance(events, list) or not all(isinstance(c, str) for c in events):
            return web.json_response({"success": False, "error": "invalid_events"}, status=400)

        tunnel = self.tunnels.get(node_id)
        expected_token = (
            tunnel.channel_token
            if tunnel
            else self.push_registry.get_known_channel_token(node_id)
        )
        if expected_token is not None and not verify_constant_time(expected_token, channel_token):
            return web.json_response({"success": False, "error": "channel_token_mismatch"}, status=403)

        sub = PushSubscription(
            node_id=node_id,
            channel_token=channel_token,
            apns_token=apns_token.lower(),
            label=str(label)[:128],
            env=env,
            enabled=enabled,
            events=events[:32],
        )
        self.push_registry.register(sub)
        return web.json_response({"success": True, "enabled": enabled})

    async def _dispatch_push_event(
        self,
        node_id: str,
        event: str,
        payload: dict[str, Any],
    ) -> None:
        subs = self.push_registry.get_for_node(node_id)
        for sub in subs:
            try:
                await self.push_notifier.notify(sub, event, payload)
            except Exception as exc:
                logger.warning("Push notification failed for %s: %s", node_id, exc)


def create_relay_app(
    config: RelayConfig | None = None,
    push_notifier: PushNotifier | None = None,
) -> web.Application:
    """Factory helper returning a configured aiohttp Application."""
    server = RelayServer(config=config, push_notifier=push_notifier)
    return server.build_app()
