"""Static integrity, localization parity, Protocol v2 crypto parity, and route coverage checks for macOS & Windows agents."""

from __future__ import annotations

import plistlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
MAC_ROOT = APP_ROOT / "macos/WakePCAgent"
WIN_ROOT = APP_ROOT / "windows/WakePCAgent"

REQUIRED_ROUTES = [
    "/api/v1/system/status",
    "/api/v1/system/telemetry",
    "/api/v1/power/shutdown",
    "/api/v1/power/restart",
    "/api/v1/power/sleep",
    "/api/v1/power/hibernate",
    "/api/v1/power/lock",
    "/api/v1/power/display-off",
    "/api/v1/power/display-on",
    "/api/v1/power/wol-peer",
    "/api/v1/schedule/shutdown",
    "/api/v1/schedule/restart",
    "/api/v1/schedule/sleep",
    "/api/v1/schedule/status",
    "/api/v1/schedule/cancel",
    "/api/v1/idle/action",
    "/api/v1/idle/notify",
    "/api/v1/audio/volume/set/",
    "/api/v1/audio/volume/up",
    "/api/v1/audio/volume/down",
    "/api/v1/audio/volume/mute",
    "/api/v1/audio/mic/set/",
    "/api/v1/audio/outputs",
    "/api/v1/audio/outputs/select",
    "/api/v1/audio/inputs",
    "/api/v1/audio/inputs/select",
    "/api/v1/display/brightness/set/",
    "/api/v1/display/brightness/up",
    "/api/v1/display/brightness/down",
    "/api/v1/media/play-pause",
    "/api/v1/media/next",
    "/api/v1/media/prev",
    "/api/v1/media/fullscreen",
    "/api/v1/screen/capture",
    "/api/v1/screen/stream/frame",
    "/api/v1/screen/stream/stop",
    "/api/v1/apps",
    "/api/v1/apps/close",
    "/api/v1/actions",
    "/api/v1/actions/run",
    "/api/v1/actions/close",
    "/api/v1/browser/open",
    "/api/v1/clipboard/set",
    "/api/v1/clipboard/get",
    "/api/v1/files/upload",
    "/api/v1/input/mouse/move",
    "/api/v1/input/mouse/scroll",
    "/api/v1/input/mouse/click",
    "/api/v1/input/mouse/drag",
    "/api/v1/input/key/text",
    "/api/v1/input/key/press",
]

FORBIDDEN_TOKENS = [
    "StoreKit",
    "PaywallView",
    "SubscriptionManager",
    "GoogleMobileAds",
    "GADBannerView",
    "Sparkle",
    "wakepc.app",
    "relay.wakepc",
    "com.wakepc",
    "app.wakepc",
    "wakepc-relay-v1",
    "room-claim",
    "_wakepc._tcp",
    "wakepc://config",
    "wakepc://paywall",
]


def _parse_strings(path: Path) -> dict[str, str]:
    pattern = re.compile(r'^\s*"([^"]+)"\s*=\s*"((?:\\.|[^"\\])*)"\s*;', re.MULTILINE)
    return {m.group(1): m.group(2) for m in pattern.finditer(path.read_text(encoding="utf-8"))}


def _check_balanced_c_like(path: Path) -> None:
    src = path.read_text(encoding="utf-8")
    out: list[str] = []
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and src[i] != "\n":
                i += 1
        elif ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and src[i : i + 2] != "*/":
                i += 1
            i += 2
        elif ch == '"':
            if src[i : i + 3] == '"""':
                end = src.find('"""', i + 3)
                i = (end + 3) if end >= 0 else n
            else:
                i += 1
                while i < n:
                    if src[i] == "\\":
                        if i + 1 < n and src[i + 1] == "(":
                            i += 2
                            depth = 1
                            while i < n and depth > 0:
                                if src[i] == "(":
                                    depth += 1
                                elif src[i] == ")":
                                    depth -= 1
                                elif src[i] == '"':
                                    i += 1
                                    while i < n and src[i] != '"':
                                        if src[i] == "\\":
                                            i += 1
                                        i += 1
                                i += 1
                        else:
                            i += 2
                    elif src[i] == '"':
                        i += 1
                        break
                    else:
                        i += 1
        elif ch == "'" and path.suffix == ".cs":
            i += 1
            while i < n and src[i] != "'":
                if src[i] == "\\":
                    i += 1
                i += 1
            i += 1
        else:
            out.append(ch)
            i += 1

    stack: list[str] = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for ch in "".join(out):
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            assert stack and stack[-1] == pairs[ch], f"Unbalanced {ch} in {path}"
            stack.pop()
    assert not stack, f"Unclosed {stack} in {path}"


def test_macos_agent_integrity_and_localizations() -> None:
    with (MAC_ROOT / "Resources/Info.plist").open("rb") as fp:
        plist = plistlib.load(fp)
    assert plist["LSUIElement"] is True
    assert "_openwakepc._tcp" in plist["NSBonjourServices"]
    assert (MAC_ROOT / "Resources/AppIcon.icns").exists()

    en = _parse_strings(MAC_ROOT / "Resources/en.lproj/Localizable.strings")
    ru = _parse_strings(MAC_ROOT / "Resources/ru.lproj/Localizable.strings")
    assert set(en.keys()) == set(ru.keys())

    tr_regex = re.compile(r'L10nMac\.tr\(\s*"([^"]+)"')
    refs: set[str] = set()
    for p in MAC_ROOT.rglob("*.swift"):
        txt = p.read_text(encoding="utf-8")
        refs.update(tr_regex.findall(txt))
        for bad in FORBIDDEN_TOKENS:
            assert bad not in txt, f"Forbidden {bad} in {p}"
        _check_balanced_c_like(p)
    assert not (refs - set(en.keys())), f"Missing Mac l10n keys: {refs - set(en.keys())}"

    crypto = (MAC_ROOT / "Core/RelayCrypto.swift").read_text(encoding="utf-8")
    assert '"openwakepc-e2ee-v2"' in crypto and '"owpc-channel-auth-v2"' in crypto and "outputByteCount: 32" in crypto

    http_src = (MAC_ROOT / "Core/HTTPServer.swift").read_text(encoding="utf-8")
    for route in REQUIRED_ROUTES:
        assert route in http_src, f"Missing route {route} in macOS HTTPServer.swift"


def test_windows_agent_integrity_and_routes() -> None:
    for xml_file in list(WIN_ROOT.rglob("*.csproj")) + list(WIN_ROOT.rglob("*.xaml")):
        ET.parse(xml_file)
    assert (WIN_ROOT / "Resources/AppIcon.ico").exists()

    cs_files = list(WIN_ROOT.rglob("*.cs"))
    assert len(cs_files) >= 6
    for p in cs_files:
        txt = p.read_text(encoding="utf-8")
        for bad in FORBIDDEN_TOKENS:
            assert bad not in txt, f"Forbidden {bad} in {p}"
        _check_balanced_c_like(p)

    crypto = (WIN_ROOT / "Core/RelayCrypto.cs").read_text(encoding="utf-8")
    assert '"openwakepc-e2ee-v2"' in crypto and '"owpc-channel-auth-v2"' in crypto and "outputLength: 32" in crypto

    http_src = (WIN_ROOT / "Core/HttpAgentServer.cs").read_text(encoding="utf-8")
    for route in REQUIRED_ROUTES:
        assert route in http_src, f"Missing route {route} in Windows HttpAgentServer.cs"

    assert "PerformanceCounter" not in (WIN_ROOT / "Core/WindowsSystem.cs").read_text(encoding="utf-8")
    assert "CGDisplayCreateImage" not in (MAC_ROOT / "Core/MacSystemController.swift").read_text(encoding="utf-8")
    for ios_file in (
        "ios/Shared/ActivityAttributes.swift",
        "ios/WakePC/Services/DeviceServices.swift",
        "ios/WakePC/Services/WatchSyncService.swift",
    ):
        assert "macCatalyst" in (APP_ROOT / ios_file).read_text(encoding="utf-8"), f"Missing Mac Catalyst guard in {ios_file}"
