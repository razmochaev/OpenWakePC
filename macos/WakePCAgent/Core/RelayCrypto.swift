import CryptoKit
import Foundation

/// OpenWakePC Protocol v2 (`openwakepc-e2ee-v2`) cryptography matching iOS, Windows, and Python 1:1.
enum RelayCrypto {
    static let protocolVersion = 2
    static let hkdfSalt = Data("openwakepc-e2ee-v2".utf8)
    static let channelAuthLabel = Data("owpc-channel-auth-v2".utf8)
    static let gcmTagLength = 16

    struct Packet: Codable, Sendable {
        let proto: Int
        let msgId: String
        let epoch: Int
        let iv: String
        let data: String
    }

    struct RpcPayload: Codable, Sendable {
        let route: String
        let params: [String: String]?
    }

    static func deriveKey(secret: String, nodeId: String) -> SymmetricKey {
        HKDF<SHA256>.deriveKey(
            inputKeyMaterial: SymmetricKey(data: Data(secret.utf8)),
            salt: hkdfSalt,
            info: Data("node:\(nodeId)".utf8),
            outputByteCount: 32
        )
    }

    static func channelToken(secret: String, nodeId: String) -> String {
        let key = deriveKey(secret: secret, nodeId: nodeId)
        let mac = HMAC<SHA256>.authenticationCode(for: channelAuthLabel, using: key)
        return Data(mac).base64EncodedString()
    }

    static func challengeSignature(secret: String, nodeId: String, nonce: String) -> String {
        let key = deriveKey(secret: secret, nodeId: nodeId)
        let authBytes = Data(HMAC<SHA256>.authenticationCode(for: channelAuthLabel, using: key))
        let nonceBytes = Data(base64Encoded: nonce) ?? Data(nonce.utf8)
        let mac = HMAC<SHA256>.authenticationCode(for: nonceBytes, using: SymmetricKey(data: authBytes))
        return Data(mac).base64EncodedString()
    }

    static func associatedData(nodeId: String) -> Data {
        Data("owpc2:\(nodeId)".utf8)
    }

    static func seal(
        plaintext: Data,
        secret: String,
        nodeId: String,
        msgId: String = UUID().uuidString.lowercased()
    ) throws -> Packet {
        let key = deriveKey(secret: secret, nodeId: nodeId)
        let aad = associatedData(nodeId: nodeId)
        let box = try AES.GCM.seal(plaintext, using: key, nonce: nil, authenticating: aad)
        return Packet(
            proto: protocolVersion,
            msgId: msgId.lowercased(),
            epoch: Int(Date().timeIntervalSince1970),
            iv: Data(box.nonce).base64EncodedString(),
            data: (box.ciphertext + box.tag).base64EncodedString()
        )
    }

    static func open(packet: Packet, secret: String, nodeId: String) throws -> Data {
        guard packet.proto == protocolVersion,
              let nonceData = Data(base64Encoded: packet.iv),
              let combined = Data(base64Encoded: packet.data),
              combined.count > gcmTagLength
        else {
            throw NSError(domain: "RelayCrypto", code: 1, userInfo: [NSLocalizedDescriptionKey: "bad_packet"])
        }
        let nonce = try AES.GCM.Nonce(data: nonceData)
        let ct = combined.prefix(combined.count - gcmTagLength)
        let tag = combined.suffix(gcmTagLength)
        let box = try AES.GCM.SealedBox(nonce: nonce, ciphertext: ct, tag: tag)
        let key = deriveKey(secret: secret, nodeId: nodeId)
        return try AES.GCM.open(box, using: key, authenticating: associatedData(nodeId: nodeId))
    }
}
