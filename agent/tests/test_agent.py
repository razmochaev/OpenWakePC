"""Comprehensive unit and API tests for the OpenWakePC Desktop Agent (Protocol v2)."""

from __future__ import annotations

import base64
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from aiohttp.test_utils import TestClient, TestServer

from agent.backends import MockSystemBackend
from agent.config import AgentConfig, CustomCommandConfig
from agent.server import AGENT_APP_KEY, create_agent_app


def _make_config(tmp_path: Path) -> AgentConfig:
    return AgentConfig(
        name="TestPC",
        device_id="test-node-001",
        device_type="windows",
        token="AgentTestSecret_123456",
        mac="AA:BB:CC:DD:EE:FF",
        ip="192.168.1.50",
        broadcast="192.168.1.255",
        api_port=9876,
        wol_port=9,
        downloads_dir=str(tmp_path / "downloads"),
        enable_bonjour=False,
        custom_commands=[
            CustomCommandConfig(
                id="sleep-cmd",
                name="Sleep Process",
                command=[sys.executable, "-c", "import time; time.sleep(30)"],
                icon="terminal",
                closable=True,
            )
        ],
    )


def test_qr_url_and_config_persistence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "agent.json"
    cfg = _make_config(tmp_path)
    cfg.save(cfg_path)
    loaded = AgentConfig.load_or_create(cfg_path)
    assert loaded.device_id == cfg.device_id
    assert loaded.token == cfg.token
    assert len(loaded.custom_commands) == 1

    url = loaded.build_qr_url()
    parsed = urlparse(url)
    assert parsed.scheme == "openwakepc"
    assert parsed.netloc == "pair"
    qs = parse_qs(parsed.query)
    assert qs["mac"] == ["AA:BB:CC:DD:EE:FF"]
    assert qs["host"] == ["192.168.1.50"]
    assert qs["port"] == ["9876"]
    assert qs["secret"] == ["AgentTestSecret_123456"]
    assert qs["os"] == ["windows"]
    assert qs["node"] == ["test-node-001"]
    assert "AgentTestSecret_123456" not in loaded.build_masked_qr_url()


@pytest.mark.asyncio
async def test_agent_all_http_endpoints(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    backend = MockSystemBackend(
        stubborn_app_ids={"101"},
        screenshot_bytes=b"X" * 90000,
    )
    app = create_agent_app(cfg, backend=backend)
    headers = {"Authorization": f"Bearer {cfg.token}"}

    async with TestClient(TestServer(app)) as client:
        # Public /api/v1/system/status discovery works without token
        pub = await client.get("/api/v1/system/status")
        assert pub.status == 200
        pub_json = await pub.json()
        assert pub_json["data"]["mac"] == "AA:BB:CC:DD:EE:FF"

        # Wrong token returns 401
        bad = await client.get("/api/v1/system/status", headers={"Authorization": "Bearer wrong_secret_999"})
        assert bad.status == 401

        # Protected endpoints reject missing auth
        no_auth = await client.get("/api/v1/system/telemetry")
        assert no_auth.status == 401

        # Authenticated /api/v1/system/status includes diagnostics and features
        st = await client.get("/api/v1/system/status", headers=headers)
        assert st.status == 200
        st_json = await st.json()
        assert st_json["success"] is True
        assert "diagnostics" in st_json
        assert "telemetry" in st_json["features"]

        # Telemetry
        tel = await (await client.get("/api/v1/system/telemetry", headers=headers)).json()
        assert tel["data"]["cpuLoad"] == 12.5
        assert tel["data"]["ramTotalGb"] == 32.0

        # Power actions
        for ep in (
            "/api/v1/power/shutdown",
            "/api/v1/power/restart",
            "/api/v1/power/sleep",
            "/api/v1/power/hibernate",
            "/api/v1/power/lock",
            "/api/v1/power/display-off",
            "/api/v1/power/display-on",
            "/api/v1/power/wake",
        ):
            r = await client.post(ep, headers=headers)
            assert r.status == 200
            assert (await r.json())["success"] is True

        # Volume, Mic & Audio devices
        r = await (await client.post("/api/v1/audio/volume/set/65", headers=headers)).json()
        assert r["data"]["volume"] == 65
        r = await (await client.post("/api/v1/audio/volume/up", headers=headers)).json()
        assert r["data"]["volume"] == 70
        r = await (await client.post("/api/v1/audio/volume/down", headers=headers)).json()
        assert r["data"]["volume"] == 65
        r = await (await client.post("/api/v1/audio/volume/mute", headers=headers)).json()
        assert r["data"]["muted"] is True

        outs = await (await client.get("/api/v1/audio/outputs", headers=headers)).json()
        assert len(outs["data"]["outputs"]) == 2
        sw = await (await client.post("/api/v1/audio/outputs/select?id=headphones", headers=headers)).json()
        assert sw["success"] is True
        assert any(o["id"] == "headphones" and o["isDefault"] for o in sw["data"]["outputs"])

        # Brightness
        r = await (await client.post("/api/v1/display/brightness/set/40", headers=headers)).json()
        assert r["data"]["brightness"] == 40
        r = await (await client.post("/api/v1/display/brightness/up", headers=headers)).json()
        assert r["data"]["brightness"] == 50
        r = await (await client.post("/api/v1/display/brightness/down", headers=headers)).json()
        assert r["data"]["brightness"] == 40

        # Media
        for ep in (
            "/api/v1/media/play-pause",
            "/api/v1/media/next",
            "/api/v1/media/prev",
            "/api/v1/media/fullscreen",
        ):
            assert (await client.post(ep, headers=headers)).status == 200

        # Screenshot direct & chunked
        direct = await (await client.get("/api/v1/screen/capture", headers=headers)).json()
        assert direct["data"]["chunkCount"] == 1
        assert base64.b64decode(direct["data"]["image"]) == backend.screenshot_bytes

        c0 = await (await client.get("/api/v1/screen/capture?chunk=0", headers=headers)).json()
        total_chunks = c0["data"]["chunkCount"]
        assert total_chunks >= 2
        reassembled = c0["data"]["image"]
        for idx in range(1, total_chunks):
            ci = await (await client.get(f"/api/v1/screen/capture?chunk={idx}", headers=headers)).json()
            reassembled += ci["data"]["image"]
        assert base64.b64decode(reassembled) == backend.screenshot_bytes

        # Running apps (soft fail -> force succeed)
        apps = await (await client.get("/api/v1/apps", headers=headers)).json()
        assert len(apps["data"]["apps"]) == 2
        soft = await client.post("/api/v1/apps/close?id=101", headers=headers)
        assert soft.status == 409
        forced = await client.post("/api/v1/apps/close?id=101&force=true", headers=headers)
        assert forced.status == 200

        # Custom actions run & close
        cmds = await (await client.get("/api/v1/actions", headers=headers)).json()
        assert cmds["data"]["commands"][0]["running"] is False
        run_res = await (await client.post("/api/v1/actions/run?id=sleep-cmd", headers=headers)).json()
        assert run_res["data"]["commands"][0]["running"] is True
        close_res = await (await client.post("/api/v1/actions/close?id=sleep-cmd", headers=headers)).json()
        assert close_res["data"]["commands"][0]["running"] is False

        # Browser & Clipboard
        bad_url = await client.post("/api/v1/browser/open?url=file:///etc/passwd", headers=headers)
        assert bad_url.status == 400
        ok_url = await client.post("/api/v1/browser/open?url=https://example.com", headers=headers)
        assert ok_url.status == 200

        await client.post("/api/v1/clipboard/set?text=hello+world", headers=headers)
        cb = await (await client.get("/api/v1/clipboard/get", headers=headers)).json()
        assert cb["data"] == {"text": "hello world", "truncated": False}

        # File upload + path traversal protection
        up = await client.post(
            "/api/v1/files/upload?name=../../evil/photo.jpg",
            headers={**headers, "Content-Type": "application/octet-stream"},
            data=b"JPEGDATA12345",
        )
        assert up.status == 200
        up_json = await up.json()
        saved_file = Path(cfg.downloads_dir) / up_json["data"]["name"]
        assert saved_file.parent == Path(cfg.downloads_dir)
        assert saved_file.read_bytes() == b"JPEGDATA12345"

        # Touchpad & keyboard
        await client.post("/api/v1/input/mouse/move?dx=99999&dy=-99999", headers=headers)
        assert ("mouse_move", (5000, -5000)) in backend.action_log
        await client.post("/api/v1/input/mouse/scroll?dx=0&dy=-12", headers=headers)
        await client.post("/api/v1/input/mouse/click?button=right&count=1", headers=headers)
        await client.post("/api/v1/input/mouse/drag?state=down", headers=headers)
        await client.post("/api/v1/input/mouse/drag?state=up", headers=headers)
        await client.post("/api/v1/input/key/text?text=hello", headers=headers)
        await client.post("/api/v1/input/key/press?key=tab&mods=alt,shift", headers=headers)
        assert ("key_press", ("tab", ["alt", "shift"])) in backend.action_log

        # Scheduled power & idle actions
        sch = await (await client.post("/api/v1/schedule/shutdown?minutes=15", headers=headers)).json()
        assert sch["data"]["hasScheduled"] is True
        assert sch["data"]["action"] == "shutdown"
        can = await (await client.post("/api/v1/schedule/cancel", headers=headers)).json()
        assert can["data"]["hasScheduled"] is False

        idle = await (await client.post("/api/v1/idle/action?action=sleep&minutes=10", headers=headers)).json()
        assert idle["data"]["idleAction"] == "sleep"
        inot = await (await client.post("/api/v1/idle/notify?hours=2", headers=headers)).json()
        assert inot["data"]["idleNotifyHours"] == 2

        # Trigger scheduler idle tick directly
        agent_srv = app[AGENT_APP_KEY]
        backend.cpu_load = 2.0
        agent_srv.scheduler.idle_streak_seconds = 595
        await agent_srv.scheduler.tick()
        assert ("power", "sleep") in backend.action_log
