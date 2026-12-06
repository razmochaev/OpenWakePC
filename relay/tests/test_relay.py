"""Unit and integration tests for common.crypto and OpenWakePC Relay Server (Protocol v2)."""

from __future__ import annotations

import asyncio
import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from common.crypto import (
    PROTOCOL_NAME,
    PROTOCOL_VERSION,
    RelayCryptoError,
    build_wol_magic_packet,
    compute_challenge_signature,
    compute_channel_token,
    decode_rpc_payload,
    derive_key,
    encode_rpc_payload,
    mask_url_secret,
    open_packet,
    seal_packet,
    validate_mac,
    validate_secret,
    verify_constant_time,
)
from relay.config import RelayConfig
from relay.push import LoggingPushNotifier
from relay.server import create_relay_app


def test_crypto_roundtrip_and_aad_binding() -> None:
    secret = "SecretKey_12345678"
    node_id = "pc-home-01"
    plaintext = encode_rpc_payload("/api/v1/schedule/shutdown", {"minutes": "30"})
    assert json.loads(plaintext.decode()) == {"route": "/api/v1/schedule/shutdown", "params": {"minutes": "30"}}

    pkt = seal_packet(plaintext, secret, node_id)
    assert pkt["proto"] == PROTOCOL_VERSION
    assert set(pkt.keys()) == {"proto", "msgId", "epoch", "iv", "data"}

    decrypted = open_packet(pkt, secret, node_id)
    route, params = decode_rpc_payload(decrypted)
    assert route == "/api/v1/schedule/shutdown"
    assert params == {"minutes": "30"}

    # Wrong secret must fail GCM tag
    with pytest.raises(RelayCryptoError):
        open_packet(pkt, "WrongSecret_123456", node_id)

    # Wrong node_id changes both HKDF info and AAD
    with pytest.raises(RelayCryptoError):
        open_packet(pkt, secret, "pc-other-02")


def test_rpc_payload_omits_empty_params() -> None:
    raw = encode_rpc_payload("/api/v1/system/status", {})
    assert json.loads(raw.decode()) == {"route": "/api/v1/system/status"}
    assert decode_rpc_payload(raw) == ("/api/v1/system/status", {})


def test_channel_auth_and_validators() -> None:
    secret = "ValidSecret_abcDEF99"
    node_id = "node-uuid-1234"
    token = compute_channel_token(secret, node_id)
    assert verify_constant_time(token, token)
    assert not verify_constant_time(token, compute_channel_token("OtherSecret_12345", node_id))
    assert len(derive_key(secret, node_id)) == 32

    assert validate_mac("aa:bb:cc:dd:ee:ff")
    assert validate_mac("AA:BB:CC:DD:EE:FF")
    assert not validate_mac("AA-BB-CC-DD-EE-FF")
    assert not validate_mac("invalid")

    assert validate_secret("Abcdef_1")
    assert not validate_secret("short")
    assert not validate_secret("bad space secret")

    masked = mask_url_secret("openwakepc://pair?mac=AA:BB:CC:DD:EE:FF&secret=mySecret123&port=9876")
    assert "mySecret123" not in masked
    assert "secret=***" in masked

    magic = build_wol_magic_packet("AA:BB:CC:DD:EE:FF")
    assert len(magic) == 102
    assert magic[:6] == b"\xff" * 6
    assert magic[6:12] == bytes.fromhex("AABBCCDDEEFF")


@pytest.mark.asyncio
async def test_relay_end_to_end_forwarding_and_push() -> None:
    notifier = LoggingPushNotifier()
    app = create_relay_app(
        RelayConfig(public_url="https://relay.selfhosted.local"),
        push_notifier=notifier,
    )
    secret = "MySuperSecretKey_99"
    node_id = "gaming-rig-01"
    channel_token = compute_channel_token(secret, node_id)

    async with TestClient(TestServer(app)) as client:
        # Discovery & health
        resp = await client.get("/v2/discovery.json")
        assert resp.status == 200
        assert (await resp.json()) == {
            "relayUrl": "https://relay.selfhosted.local",
            "protocol": PROTOCOL_NAME,
        }

        health = await client.get("/v2/health")
        assert (await health.json()) == {"ok": True, "protocol": PROTOCOL_NAME, "nodes": 0}

        # Register push notification before agent connects
        push_resp = await client.post(
            f"/v2/notify/{node_id}",
            json={
                "channelToken": channel_token,
                "apnsToken": "0123456789abcdef0123456789abcdef",
                "label": "Gaming PC",
                "env": "production",
                "enabled": True,
                "events": ["presence", "idle"],
            },
        )
        assert push_resp.status == 200
        assert (await push_resp.json())["success"] is True

        # Wrong channel token rejected for push
        bad_push = await client.post(
            f"/v2/notify/{node_id}",
            json={
                "channelToken": compute_channel_token("AnotherSecret_999", node_id),
                "apnsToken": "0123456789abcdef0123456789abcdef",
                "label": "Hijack",
                "env": "production",
                "enabled": True,
                "events": [],
            },
        )
        assert bad_push.status == 403

        # Dispatching while agent offline -> 502
        offline_pkt = seal_packet(encode_rpc_payload("/api/v1/system/status"), secret, node_id)
        offline_resp = await client.post(f"/v2/dispatch/{node_id}?timeout=5", json=offline_pkt)
        assert offline_resp.status == 502

        # Connect agent over Protocol v2 WebSocket challenge-response
        async with client.ws_connect(f"/v2/tunnel/{node_id}") as ws:
            ch = await ws.receive_json()
            assert ch["kind"] == "auth_challenge"
            sig = compute_challenge_signature(secret, node_id, ch["nonce"])
            await ws.send_json({"kind": "auth_response", "token": channel_token, "signature": sig})
            auth_ok = await ws.receive_json()
            assert auth_ok == {"kind": "auth_ok", "node": node_id}

            # Presence online push was dispatched
            assert any(e["event"] == "pc_online" for e in notifier.sent_events)

            async def agent_loop() -> None:
                msg = await ws.receive_json()
                assert msg["kind"] == "rpc"
                req_plain = open_packet(msg["packet"], secret, node_id)
                route, params = decode_rpc_payload(req_plain)
                assert route == "/api/v1/audio/volume/set/42"
                assert params == {}
                reply_bytes = json.dumps({"success": True, "data": {"volume": 42}}).encode()
                resp_pkt = seal_packet(reply_bytes, secret, node_id, msg_id=msg["reqId"])
                await ws.send_json({"kind": "rpc_reply", "reqId": msg["reqId"], "packet": resp_pkt})

            agent_task = asyncio.create_task(agent_loop())

            req_pkt = seal_packet(encode_rpc_payload("/api/v1/audio/volume/set/42"), secret, node_id)
            send_resp = await client.post(f"/v2/dispatch/{node_id}?timeout=5", json=req_pkt)
            assert send_resp.status == 200
            resp_pkt = await send_resp.json()
            plain = open_packet(resp_pkt, secret, node_id)
            assert json.loads(plain.decode()) == {"success": True, "data": {"volume": 42}}
            await agent_task

            # Agent sends idle event -> relay dispatches push
            await ws.send_json({"kind": "event", "name": "idle", "hours": 2})
            await asyncio.sleep(0.05)
            assert any(e["event"] == "pc_idle" for e in notifier.sent_events)
