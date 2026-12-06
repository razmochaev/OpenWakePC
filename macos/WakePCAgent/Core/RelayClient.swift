import Foundation

/// Persistent E2EE WebSocket client speaking OpenWakePC Protocol v2 (`/v2/tunnel/<nodeId>`).
/// Connects exclusively to the user's self-hosted relay server.
@MainActor
final class RelayClient: ObservableObject {
    @Published private(set) var isOnline = false
    @Published private(set) var lastStatusMessage = L10nMac.tr("relay_status_off")

    private let config: AgentConfig
    private let commandDispatcher: (String, [String: String], Bool) async -> Data
    private var runTask: Task<Void, Never>?
    private var wsTask: URLSessionWebSocketTask?
    private var heartbeatTask: Task<Void, Never>?

    init(
        config: AgentConfig,
        commandDispatcher: @escaping (String, [String: String], Bool) async -> Data
    ) {
        self.config = config
        self.commandDispatcher = commandDispatcher
    }

    func start() {
        stop()
        if config.relayMode == "off" {
            lastStatusMessage = L10nMac.tr("relay_status_off")
            return
        }
        let hasCustom = !config.customRelayURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ ")).isEmpty
        let hasDisc = !config.relayDiscoveryURL.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        guard hasCustom || hasDisc else {
            lastStatusMessage = L10nMac.tr("relay_status_off")
            return
        }
        runTask = Task { [weak self] in
            await self?.runLoop()
        }
    }

    func stop() {
        heartbeatTask?.cancel()
        heartbeatTask = nil
        wsTask?.cancel(with: .goingAway, reason: nil)
        wsTask = nil
        runTask?.cancel()
        runTask = nil
        isOnline = false
    }

    func sendIdleNotify(hours: Int) {
        guard let wsTask, isOnline else { return }
        let frame: [String: Any] = ["kind": "event", "name": "idle", "hours": hours]
        if let data = try? JSONSerialization.data(withJSONObject: frame),
           let text = String(data: data, encoding: .utf8) {
            wsTask.send(.string(text)) { _ in }
        }
    }

    private func resolveBaseURL() async -> String? {
        let custom = config.customRelayURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        if !custom.isEmpty {
            return custom
        }
        let discRaw = config.relayDiscoveryURL.trimmingCharacters(in: .whitespacesAndNewlines)
        if !discRaw.isEmpty,
           let url = URL(string: discRaw),
           let (data, _) = try? await URLSession.shared.data(from: url),
           let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let resolved = obj["relayUrl"] as? String,
           !resolved.isEmpty {
            return resolved.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        }
        return nil
    }

    private func runLoop() async {
        var backoff: UInt64 = 1
        while !Task.isCancelled {
            do {
                guard let baseURL = await resolveBaseURL() else {
                    lastStatusMessage = L10nMac.tr("relay_status_off")
                    try? await Task.sleep(nanoseconds: 5_000_000_000)
                    continue
                }
                let wsBase = baseURL
                    .replacingOccurrences(of: "https://", with: "wss://")
                    .replacingOccurrences(of: "http://", with: "ws://")
                guard let wsURL = URL(string: "\(wsBase)/v2/tunnel/\(config.deviceId)") else {
                    lastStatusMessage = "Invalid relay URL"
                    return
                }

                let ws = URLSession.shared.webSocketTask(with: wsURL)
                self.wsTask = ws
                ws.resume()

                // 1. Receive auth_challenge frame
                let challengeObj = try await receiveJSON(from: ws)
                guard challengeObj["kind"] as? String == "auth_challenge",
                      let nonce = challengeObj["nonce"] as? String
                else {
                    throw NSError(domain: "RelayClient", code: 2, userInfo: [NSLocalizedDescriptionKey: "expected auth_challenge"])
                }

                // 2. Send channel token + HMAC signature
                let token = RelayCrypto.channelToken(secret: config.token, nodeId: config.deviceId)
                let signature = RelayCrypto.challengeSignature(secret: config.token, nodeId: config.deviceId, nonce: nonce)
                try await sendJSON(["kind": "auth_response", "token": token, "signature": signature], over: ws)

                // 3. Receive auth_ok frame
                let readyObj = try await receiveJSON(from: ws)
                guard readyObj["kind"] as? String == "auth_ok" else {
                    throw NSError(domain: "RelayClient", code: 3, userInfo: [NSLocalizedDescriptionKey: "expected auth_ok"])
                }

                backoff = 1
                isOnline = true
                lastStatusMessage = L10nMac.tr("relay_status_online_custom")
                startHeartbeat(ws: ws)

                // 4. Process incoming encrypted RPC frames
                while !Task.isCancelled {
                    let frame = try await receiveJSON(from: ws)
                    let kind = frame["kind"] as? String ?? ""
                    if kind == "rpc" {
                        await handleRPCFrame(frame, over: ws)
                    }
                }
            } catch {
                isOnline = false
                heartbeatTask?.cancel()
                heartbeatTask = nil
                wsTask?.cancel(with: .abnormalClosure, reason: nil)
                wsTask = nil
                lastStatusMessage = "Reconnecting (\(error.localizedDescription))"
                try? await Task.sleep(nanoseconds: backoff * 1_000_000_000)
                backoff = min(backoff * 2, 30)
            }
        }
    }

    private func startHeartbeat(ws: URLSessionWebSocketTask) {
        heartbeatTask?.cancel()
        heartbeatTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 25_000_000_000)
                try? await self?.sendJSON(["kind": "heartbeat"], over: ws)
            }
        }
    }

    private func handleRPCFrame(_ frame: [String: Any], over ws: URLSessionWebSocketTask) async {
        let reqId = frame["reqId"] as? String ?? UUID().uuidString.lowercased()
        guard let pktDict = frame["packet"],
              let pktData = try? JSONSerialization.data(withJSONObject: pktDict),
              let packet = try? JSONDecoder().decode(RelayCrypto.Packet.self, from: pktData)
        else { return }

        let responsePlain: Data
        do {
            let plain = try RelayCrypto.open(packet: packet, secret: config.token, nodeId: config.deviceId)
            let rpc = try JSONDecoder().decode(RelayCrypto.RpcPayload.self, from: plain)
            if rpc.route.contains("..") || rpc.route.contains("//") {
                responsePlain = Data(#"{"success":false,"message":"bad_route"}"#.utf8)
            } else {
                responsePlain = await commandDispatcher(rpc.route, rpc.params ?? [:], true)
            }
        } catch {
            responsePlain = Data(#"{"success":false,"message":"decrypt_failed"}"#.utf8)
        }

        if let sealed = try? RelayCrypto.seal(
            plaintext: responsePlain,
            secret: config.token,
            nodeId: config.deviceId,
            msgId: reqId
        ),
           let sealedData = try? JSONEncoder().encode(sealed),
           let sealedObj = try? JSONSerialization.jsonObject(with: sealedData) {
            try? await sendJSON(["kind": "rpc_reply", "reqId": reqId, "packet": sealedObj], over: ws)
        }
    }

    private func sendJSON(_ obj: [String: Any], over ws: URLSessionWebSocketTask) async throws {
        let data = try JSONSerialization.data(withJSONObject: obj)
        let text = String(decoding: data, as: UTF8.self)
        try await ws.send(.string(text))
    }

    private func receiveJSON(from ws: URLSessionWebSocketTask) async throws -> [String: Any] {
        let msg = try await ws.receive()
        let rawData: Data
        switch msg {
        case .string(let s): rawData = Data(s.utf8)
        case .data(let d): rawData = d
        @unknown default: rawData = Data()
        }
        guard let obj = try JSONSerialization.jsonObject(with: rawData) as? [String: Any] else {
            throw NSError(domain: "RelayClient", code: 4, userInfo: [NSLocalizedDescriptionKey: "invalid json"])
        }
        return obj
    }
}
