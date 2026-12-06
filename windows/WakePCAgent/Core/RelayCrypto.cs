using System;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Serialization;

namespace WakePCAgent.Core;

public sealed class RelayPacket
{
    [JsonPropertyName("proto")] public int Proto { get; set; } = 2;
    [JsonPropertyName("msgId")] public string MsgId { get; set; } = "";
    [JsonPropertyName("epoch")] public long Epoch { get; set; }
    [JsonPropertyName("iv")] public string Iv { get; set; } = "";
    [JsonPropertyName("data")] public string Data { get; set; } = "";
}

public sealed class RelayRpcPayload
{
    [JsonPropertyName("route")] public string Route { get; set; } = "/api/v1/system/status";
    [JsonPropertyName("params")] public Dictionary<string, string>? Params { get; set; }
}

/// <summary>
/// OpenWakePC Protocol v2 (`openwakepc-e2ee-v2`) cryptography matching iOS CryptoKit, macOS, and Python 1:1.
/// </summary>
public static class RelayCrypto
{
    public const int ProtocolVersion = 2;
    private static readonly byte[] HkdfSalt = Encoding.UTF8.GetBytes("openwakepc-e2ee-v2");
    private static readonly byte[] ChannelAuthLabel = Encoding.UTF8.GetBytes("owpc-channel-auth-v2");
    private const int GcmIvBytes = 12;
    private const int GcmTagBytes = 16;

    public static byte[] DeriveKey(string secret, string nodeId)
    {
        return HKDF.DeriveKey(
            HashAlgorithmName.SHA256,
            ikm: Encoding.UTF8.GetBytes(secret),
            outputLength: 32,
            salt: HkdfSalt,
            info: Encoding.UTF8.GetBytes($"node:{nodeId}"));
    }

    public static string ChannelToken(byte[] key)
    {
        var mac = HMACSHA256.HashData(key, ChannelAuthLabel);
        return Convert.ToBase64String(mac);
    }

    public static string ChallengeSignature(string nonce, byte[] key)
    {
        var authBytes = HMACSHA256.HashData(key, ChannelAuthLabel);
        byte[] nonceBytes;
        try { nonceBytes = Convert.FromBase64String(nonce); }
        catch { nonceBytes = Encoding.UTF8.GetBytes(nonce); }
        var mac = HMACSHA256.HashData(authBytes, nonceBytes);
        return Convert.ToBase64String(mac);
    }

    public static byte[] AssociatedData(string nodeId) =>
        Encoding.UTF8.GetBytes($"owpc2:{nodeId}");

    public static RelayPacket Seal(byte[] plaintext, byte[] key, string nodeId, string? msgId = null)
    {
        var iv = RandomNumberGenerator.GetBytes(GcmIvBytes);
        var ciphertext = new byte[plaintext.Length];
        var tag = new byte[GcmTagBytes];
        var aad = AssociatedData(nodeId);

        using var aes = new AesGcm(key, GcmTagBytes);
        aes.Encrypt(iv, plaintext, ciphertext, tag, aad);

        var combined = new byte[ciphertext.Length + tag.Length];
        Buffer.BlockCopy(ciphertext, 0, combined, 0, ciphertext.Length);
        Buffer.BlockCopy(tag, 0, combined, ciphertext.Length, tag.Length);

        return new RelayPacket
        {
            Proto = ProtocolVersion,
            MsgId = (msgId ?? Guid.NewGuid().ToString("D")).ToLowerInvariant(),
            Epoch = DateTimeOffset.UtcNow.ToUnixTimeSeconds(),
            Iv = Convert.ToBase64String(iv),
            Data = Convert.ToBase64String(combined)
        };
    }

    public static byte[] Open(RelayPacket packet, byte[] key, string nodeId)
    {
        if (packet.Proto != ProtocolVersion)
            throw new CryptographicException("bad_version");

        var iv = Convert.FromBase64String(packet.Iv);
        var combined = Convert.FromBase64String(packet.Data);
        if (iv.Length != GcmIvBytes || combined.Length <= GcmTagBytes)
            throw new CryptographicException("bad_packet");

        var ctLen = combined.Length - GcmTagBytes;
        var ciphertext = combined.AsSpan(0, ctLen);
        var tag = combined.AsSpan(ctLen, GcmTagBytes);
        var plaintext = new byte[ctLen];

        using var aes = new AesGcm(key, GcmTagBytes);
        aes.Decrypt(iv, ciphertext, tag, plaintext, AssociatedData(nodeId));
        return plaintext;
    }
}
