import Foundation

/// Self-hosted E2EE Relay client (OpenWakePC Protocol v2) shared between OpenWakePC and WakePCWidgetExtension.
/// Connects exclusively to the user's own self-hosted relay URL or optional `/v2/discovery.json` endpoint.
public actor RelayClient {
    public static let shared = RelayClient()

    private struct DiscoveryResponse: Decodable {
        let relayUrl: String?
    }

    private let storage: SharedStorage
    private let session: URLSession

    public init(storage: SharedStorage = .shared, session: URLSession = .shared) {
        self.storage = storage
        self.session = session
    }

    public func resolveBaseURL() async throws -> String {
        guard storage.useCustomRelay else {
            throw NetworkError.relayNotConfigured
        }

        let custom = storage.customRelayURL
        if !custom.isEmpty {
            return custom
        }

        let rawDiscovery = storage.relayDiscoveryURL
        guard !rawDiscovery.isEmpty else {
            throw NetworkError.relayNotConfigured
        }

        if let cached = storage.cachedDiscoveredRelayURL(),
           Date().timeIntervalSince1970 - cached.timestamp < SharedConfig.relayDiscoveryCacheTTL {
            return cached.url
        }

        if let url = URL(string: rawDiscovery) {
            var request = URLRequest(url: url)
            request.timeoutInterval = 8.0
            if let (data, response) = try? await session.data(for: request),
               let http = response as? HTTPURLResponse,
               (200..<300).contains(http.statusCode),
               let decoded = try? JSONDecoder().decode(DiscoveryResponse.self, from: data),
               let rawURL = decoded.relayUrl {
                let resolved = rawURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
                if !resolved.isEmpty {
                    storage.saveDiscoveredRelayURL(resolved)
                    return resolved
                }
            }
        }

        throw NetworkError.relayNotConfigured
    }

    public func sendCommand(
        profile: PCProfile,
        path: String,
        query: [String: String] = [:],
        timeoutSec: Int = 10
    ) async throws -> Data {
        guard let nodeId = profile.deviceId, !nodeId.isEmpty, !profile.token.isEmpty else {
            throw NetworkError.unauthorized
        }

        let baseURL = try await resolveBaseURL()
        guard let encodedNodeId = nodeId.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed),
              let url = URL(string: "\(baseURL)/v2/dispatch/\(encodedNodeId)?timeout=\(timeoutSec)")
        else {
            throw NetworkError.connectionFailed("Invalid relay URL")
        }

        let payload = RelayCrypto.RpcPayload(route: path, params: query)
        let plaintext = try JSONEncoder().encode(payload)

        for attempt in 0..<3 {
            let packet = try RelayCrypto.seal(
                plaintext: plaintext,
                secret: profile.token,
                nodeId: nodeId
            )

            var request = URLRequest(url: url)
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.timeoutInterval = TimeInterval(timeoutSec + 4)
            request.httpBody = try JSONEncoder().encode(packet)

            let (data, response): (Data, URLResponse)
            do {
                (data, response) = try await session.data(for: request)
            } catch let urlErr as URLError where urlErr.code == .timedOut {
                throw NetworkError.timeout
            } catch {
                throw NetworkError.connectionFailed(error.localizedDescription)
            }

            guard let http = response as? HTTPURLResponse else {
                throw NetworkError.connectionFailed("Invalid relay HTTP response")
            }

            switch http.statusCode {
            case 200..<300:
                let respPacket = try JSONDecoder().decode(RelayCrypto.Packet.self, from: data)
                return try RelayCrypto.open(
                    packet: respPacket,
                    secret: profile.token,
                    nodeId: nodeId
                )
            case 429:
                if attempt < 2 {
                    let retryAfter = TimeInterval(http.value(forHTTPHeaderField: "Retry-After") ?? "") ?? 1.5
                    let waitSec = min(max(retryAfter, 0.5), 5.0)
                    try? await Task.sleep(nanoseconds: UInt64(waitSec * 1_000_000_000))
                    continue
                }
                throw NetworkError.connectionFailed("Relay HTTP 429")
            case 401, 403:
                throw NetworkError.unauthorized
            case 502:
                throw NetworkError.agentOffline
            case 504:
                throw NetworkError.timeout
            default:
                throw NetworkError.connectionFailed("Relay HTTP \(http.statusCode)")
            }
        }
        throw NetworkError.connectionFailed("Relay HTTP 429")
    }
}
