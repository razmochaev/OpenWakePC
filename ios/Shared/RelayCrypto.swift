import CryptoKit
import Foundation

/// OpenWakePC Protocol v2 (`openwakepc-e2ee-v2`) cryptography.
/// Matches `common/crypto.py`, macOS, and Windows implementations 1:1.
public enum RelayCrypto {
    public static let protocolVersion = 2
    public static let hkdfSalt = Data("openwakepc-e2ee-v2".utf8)
    public static let channelAuthLabel = Data("owpc-channel-auth-v2".utf8)
    public static let gcmTagLength = 16

    public struct RpcPayload: Codable, Sendable {
        public let route: String
        public let params: [String: String]?

        public init(route: String, params: [String: String] = [:]) {
            self.route = route
            self.params = params.isEmpty ? nil : params
        }
    }

    public struct Packet: Codable, Sendable {
        public let proto: Int
        public let msgId: String
        public let epoch: Int
        public let iv: String
        public let data: String
    }

    public static func deriveKey(secret: String, nodeId: String) -> SymmetricKey {
        HKDF<SHA256>.deriveKey(
            inputKeyMaterial: SymmetricKey(data: Data(secret.utf8)),
            salt: hkdfSalt,
            info: Data("node:\(nodeId)".utf8),
            outputByteCount: 32
        )
    }

    public static func channelToken(secret: String, nodeId: String) -> String {
        let key = deriveKey(secret: secret, nodeId: nodeId)
        let mac = HMAC<SHA256>.authenticationCode(for: channelAuthLabel, using: key)
        return Data(mac).base64EncodedString()
    }

    public static func challengeSignature(secret: String, nodeId: String, nonce: String) -> String {
        let key = deriveKey(secret: secret, nodeId: nodeId)
        let authBytes = Data(HMAC<SHA256>.authenticationCode(for: channelAuthLabel, using: key))
        let nonceBytes = Data(base64Encoded: nonce) ?? Data(nonce.utf8)
        let mac = HMAC<SHA256>.authenticationCode(for: nonceBytes, using: SymmetricKey(data: authBytes))
        return Data(mac).base64EncodedString()
    }

    public static func associatedData(nodeId: String) -> Data {
        Data("owpc2:\(nodeId)".utf8)
    }

    public static func seal(
        plaintext: Data,
        secret: String,
        nodeId: String,
        msgId: String = UUID().uuidString.lowercased(),
        epoch: Int = Int(Date().timeIntervalSince1970)
    ) throws -> Packet {
        let key = deriveKey(secret: secret, nodeId: nodeId)
        let aad = associatedData(nodeId: nodeId)
        let sealedBox = try AES.GCM.seal(plaintext, using: key, nonce: nil, authenticating: aad)
        let combinedCiphertextAndTag = sealedBox.ciphertext + sealedBox.tag

        return Packet(
            proto: protocolVersion,
            msgId: msgId.lowercased(),
            epoch: epoch,
            iv: Data(sealedBox.nonce).base64EncodedString(),
            data: combinedCiphertextAndTag.base64EncodedString()
        )
    }

    public static func open(
        packet: Packet,
        secret: String,
        nodeId: String
    ) throws -> Data {
        guard packet.proto == protocolVersion,
              let nonceData = Data(base64Encoded: packet.iv),
              let combined = Data(base64Encoded: packet.data),
              combined.count > gcmTagLength
        else {
            throw NetworkError.connectionFailed("Malformed E2EE packet")
        }

        let nonce = try AES.GCM.Nonce(data: nonceData)
        let ciphertext = combined.prefix(combined.count - gcmTagLength)
        let tag = combined.suffix(gcmTagLength)
        let sealedBox = try AES.GCM.SealedBox(nonce: nonce, ciphertext: ciphertext, tag: tag)
        let key = deriveKey(secret: secret, nodeId: nodeId)
        let aad = associatedData(nodeId: nodeId)
        return try AES.GCM.open(sealedBox, using: key, authenticating: aad)
    }
}
