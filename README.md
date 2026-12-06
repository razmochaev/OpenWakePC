# OpenWakePC v2

**OpenWakePC** by **[razmochaev](https://razmochaev.com)** — 100% free, open-source Wake-on-LAN and remote PC hardware control ecosystem for **iOS**, **macOS**, **Windows**, and **Linux** with its own **OpenWakePC Protocol v2** (`openwakepc-e2ee-v2`) and self-hosted zero-knowledge E2EE relay.

No subscriptions, no paywalls, no ads, no third-party tracking, and no third-party cloud dependencies.

## Downloads

Pre-built binaries are published on the [GitHub Releases](https://github.com/razmochaev/OpenWakePC/releases) page:

| Platform | Artifact | Requirements |
| --- | --- | --- |
| **iOS (iPhone / iPad)** | `OpenWakePC-iOS.ipa` (unsigned) | iOS 16.6+ (sign via Xcode / AltStore / SideStore) |
| **macOS Menu Bar Agent** | `OpenWakePC-Agent-macOS-arm64.dmg` | macOS 14.0+ (Apple Silicon) |
| **Windows Tray Agent** | `OpenWakePC-Agent-Windows-x64.zip` | Windows 10/11 x64 (self-contained `.exe`) |
| **Linux / CLI Agent & Relay** | Source / Docker (`relay/Dockerfile`) | Python 3.11+ |

## Architecture (OpenWakePC Protocol v2)

| Component | Directory | Stack |
| --- | --- | --- |
| **E2EE Crypto & WoL** | `common/` | Python (`cryptography`), HKDF-SHA256 + AES-256-GCM |
| **Self-Hosted E2EE Relay** | `relay/` | Python (`aiohttp`) + Docker (`:9877`, `/v2/...`) |
| **Cross-Platform CLI Agent** | `agent/` | Python (`aiohttp`, `:9876`, `_openwakepc._tcp`) |
| **Native macOS Menu Bar Agent** | `macos/WakePCAgent/` | Swift 5 + SwiftUI, CoreAudio, DisplayServices + DDC/CI, ScreenCaptureKit |
| **Native Windows WPF Agent** | `windows/WakePCAgent/` | C# / .NET 8 WPF + Tray, NAudio, WMI, Win32 SendInput |
| **Native iOS App + Widgets** | `ios/` | SwiftUI, WidgetKit, ActivityKit, AppIntents, Control Center (iOS 18) |

### Protocol v2 Highlights

- **Local LAN API:** `http://<host>:9876/api/v1/...` with `Authorization: Bearer <secret>`
- **Discovery & Pairing:** Bonjour `_openwakepc._tcp` + QR deep link `openwakepc://pair?...`
- **Zero-Knowledge Self-Hosted Relay (`openwakepc-e2ee-v2`):**
  - Key derivation: `HKDF-SHA256(ikm=secret, salt="openwakepc-e2ee-v2", info="node:<nodeId>", len=32)`
  - Tunnel auth: challenge-response HMAC (`owpc-channel-auth-v2`) over `/v2/tunnel/{nodeId}`
  - Packet encryption: `AES-256-GCM` with AAD `owpc2:<nodeId>`, JSON packet `{proto, msgId, epoch, iv, data}`
  - RPC dispatch: `POST /v2/dispatch/{nodeId}` — relay never sees plaintext commands or keys.

### Design System

All native interfaces (iOS, Widgets, macOS Menu Bar Agent, Windows WPF Agent) share the **Precision Industrial Hardware Deck** visual system with 6 curated high-contrast themes: **Slate Studio**, **Paper Mono**, **Copper Deck**, **Nordic Frost**, **Cobalt Forge**, and **Phosphor Raw**.

## Quick Start

### 1. Run Self-Hosted E2EE Relay (Optional — for access outside home Wi-Fi)

```bash
cd relay
docker build -t openwakepc-relay -f Dockerfile ..
docker run -d --name openwakepc-relay -p 9877:9877 \
  -e OPENWAKEPC_RELAY_PUBLIC_URL=https://relay.yourdomain.com \
  openwakepc-relay
```

Or directly via Python:

```bash
pip install -e ".[dev]"
openwakepc-relay --port 9877 --public-url https://relay.yourdomain.com
```

### 2. Run Desktop Agent (Linux / CLI)

```bash
pip install -e ".[agent]"
openwakepc-agent --port 9876
# Optional: attach to your self-hosted relay
openwakepc-agent --port 9876 --relay-url https://relay.yourdomain.com
```

### 3. Build Native Apple Targets (macOS)

```bash
brew install xcodegen

# macOS Menu Bar Agent
cd macos/WakePCAgent && xcodegen generate && open WakePCAgent.xcodeproj

# iOS App + Widget Extension
cd ../../ios && xcodegen generate && open WakePC.xcodeproj
```

### 4. Build Native Windows Agent

```powershell
dotnet publish windows/WakePCAgent/WakePCAgent.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true
```

### 5. Run Tests

```bash
pip install -e ".[dev]"
pytest -v
```

## License

MIT License — © 2026 [razmochaev](https://razmochaev.com)
