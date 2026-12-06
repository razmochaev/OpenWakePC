"""
OpenWakePC Protocol v2 (`openwakepc-e2ee-v2`) cryptography, validators, and Wake-on-LAN sender.

Protocol specification (shared across Python, Swift CryptoKit, and .NET AesGcm):
- Key derivation:     HKDF-SHA256(ikm=secret.utf8, salt="openwakepc-e2ee-v2", info="node:<nodeId>", length=32)
- Channel auth key:   HMAC-SHA256(key=derivedKey, msg="owpc-channel-auth-v2")
- Channel token:      Base64(channelAuthKey)
- Challenge signature:Base64(HMAC-SHA256(key=channelAuthKey, msg=nonceBytes))
- AAD:                "owpc2:<nodeId>" (UTF-8)
- Encryption:         AES-256-GCM(key=derivedKey, iv=12 random bytes, plaintext, aad)
- Packet JSON:        {"proto": 2, "msgId": "<uuid>", "epoch": <unix_sec>, "iv": "<b64>", "data": "<b64 ct||tag>"}
- RPC payload JSON:   {"route": "/api/v1/...", "params": {...}} (params omitted when empty)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import socket
import time
import uuid
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PROTOCOL_VERSION = 2
PROTOCOL_NAME = "openwakepc-e2ee-v2"
HKDF_SALT = b"openwakepc-e2ee-v2"
CHANNEL_AUTH_LABEL = b"owpc-channel-auth-v2"
AAD_PREFIX = "owpc2:"
HKDF_INFO_PREFIX = "node:"
AES_GCM_IV_BYTES = 12
AES_GCM_TAG_BYTES = 16
DERIVED_KEY_BYTES = 32

MAC_REGEX = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
SECRET_REGEX = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SECRET_URL_MASK_REGEX = re.compile(r"(secret|token)=[^&]+")


class RelayCryptoError(ValueError):
    """Raised when an E2EE packet is malformed or fails authentication."""


def derive_key(secret: str, node_id: str) -> bytes:
    """Derive a 32-byte AES-256 symmetric key via HKDF-SHA256."""
    if not secret:
        raise RelayCryptoError("Secret must not be empty")
    if not node_id:
        raise RelayCryptoError("Node ID must not be empty")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=DERIVED_KEY_BYTES,
        salt=HKDF_SALT,
        info=f"{HKDF_INFO_PREFIX}{node_id}".encode("utf-8"),
    )
    return hkdf.derive(secret.encode("utf-8"))


def _channel_auth_bytes(secret: str, node_id: str) -> bytes:
    key = derive_key(secret, node_id)
    return hmac.new(key, CHANNEL_AUTH_LABEL, hashlib.sha256).digest()


def compute_channel_token(secret: str, node_id: str) -> str:
    """Compute Base64(HMAC-SHA256(derivedKey, 'owpc-channel-auth-v2'))."""
    return base64.b64encode(_channel_auth_bytes(secret, node_id)).decode("ascii")


def compute_challenge_signature(secret: str, node_id: str, nonce: str) -> str:
    """Compute Base64(HMAC-SHA256(channelAuthKey, nonceBytes)) for tunnel challenge-response."""
    auth_bytes = _channel_auth_bytes(secret, node_id)
    try:
        nonce_bytes = base64.b64decode(nonce, validate=True)
    except Exception:
        nonce_bytes = nonce.encode("utf-8")
    digest = hmac.new(auth_bytes, nonce_bytes, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def verify_constant_time(expected: str, provided: str) -> bool:
    """Constant-time ASCII string comparison."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected.encode("ascii"), provided.encode("ascii"))


def make_aad(node_id: str) -> bytes:
    """Build Associated Authenticated Data 'owpc2:<nodeId>'."""
    return f"{AAD_PREFIX}{node_id}".encode("utf-8")


def seal_packet(
    plaintext: bytes,
    secret: str,
    node_id: str,
    *,
    msg_id: str | None = None,
    epoch: int | None = None,
    iv: bytes | None = None,
) -> dict[str, Any]:
    """Encrypt plaintext into an OpenWakePC v2 E2EE packet."""
    key = derive_key(secret, node_id)
    aad = make_aad(node_id)
    nonce = iv if iv is not None else os.urandom(AES_GCM_IV_BYTES)
    if len(nonce) != AES_GCM_IV_BYTES:
        raise RelayCryptoError(f"IV must be {AES_GCM_IV_BYTES} bytes")

    ciphertext_and_tag = AESGCM(key).encrypt(nonce, plaintext, aad)
    return {
        "proto": PROTOCOL_VERSION,
        "msgId": (msg_id or str(uuid.uuid4())).lower(),
        "epoch": int(epoch if epoch is not None else time.time()),
        "iv": base64.b64encode(nonce).decode("ascii"),
        "data": base64.b64encode(ciphertext_and_tag).decode("ascii"),
    }


def open_packet(packet: dict[str, Any], secret: str, node_id: str) -> bytes:
    """Authenticate and decrypt an OpenWakePC v2 E2EE packet."""
    if not isinstance(packet, dict):
        raise RelayCryptoError("Packet must be a JSON object")
    if packet.get("proto") != PROTOCOL_VERSION:
        raise RelayCryptoError("Unsupported protocol version")

    iv_b64 = packet.get("iv")
    data_b64 = packet.get("data")
    if not isinstance(iv_b64, str) or not isinstance(data_b64, str):
        raise RelayCryptoError("Packet missing 'iv' or 'data' base64 fields")

    try:
        nonce = base64.b64decode(iv_b64, validate=True)
        combined = base64.b64decode(data_b64, validate=True)
    except Exception as exc:
        raise RelayCryptoError("Invalid base64 encoding in packet") from exc

    if len(nonce) != AES_GCM_IV_BYTES:
        raise RelayCryptoError("Invalid AES-GCM IV length")
    if len(combined) <= AES_GCM_TAG_BYTES:
        raise RelayCryptoError("Ciphertext payload too short (must exceed 16-byte GCM tag)")

    key = derive_key(secret, node_id)
    aad = make_aad(node_id)
    try:
        return AESGCM(key).decrypt(nonce, combined, aad)
    except InvalidTag as exc:
        raise RelayCryptoError("AES-GCM authentication failed") from exc


def validate_packet_structure(packet: Any) -> tuple[bool, str]:
    """Validate relay packet shape without decrypting (used by zero-knowledge relay)."""
    if not isinstance(packet, dict):
        return False, "Packet must be a JSON object"
    if packet.get("proto") != PROTOCOL_VERSION:
        return False, "Unsupported protocol version"
    msg_id = packet.get("msgId")
    if not isinstance(msg_id, str) or not msg_id or len(msg_id) > 128:
        return False, "Invalid packet msgId"
    epoch = packet.get("epoch")
    if not isinstance(epoch, int) or isinstance(epoch, bool):
        return False, "Invalid packet epoch"
    iv_b64 = packet.get("iv")
    data_b64 = packet.get("data")
    if not isinstance(iv_b64, str) or not isinstance(data_b64, str):
        return False, "Missing iv or data"
    try:
        nonce = base64.b64decode(iv_b64, validate=True)
        combined = base64.b64decode(data_b64, validate=True)
    except Exception:
        return False, "Invalid base64 in iv or data"
    if len(nonce) != AES_GCM_IV_BYTES:
        return False, "Invalid IV length"
    if len(combined) <= AES_GCM_TAG_BYTES:
        return False, "Ciphertext shorter than GCM tag"
    return True, ""


def encode_rpc_payload(route: str, params: dict[str, str] | None = None) -> bytes:
    """Encode internal RPC payload JSON; omits 'params' when empty."""
    payload: dict[str, Any] = {"route": route}
    if params:
        payload["params"] = {str(k): str(v) for k, v in params.items()}
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def decode_rpc_payload(plaintext: bytes) -> tuple[str, dict[str, str]]:
    """Decode internal RPC payload JSON into (route, params_dict)."""
    try:
        obj = json.loads(plaintext.decode("utf-8"))
    except Exception as exc:
        raise RelayCryptoError("Invalid RPC JSON") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("route"), str):
        raise RelayCryptoError("RPC payload missing 'route'")
    raw_params = obj.get("params") or {}
    if not isinstance(raw_params, dict):
        raise RelayCryptoError("RPC 'params' must be an object")
    params = {str(k): str(v) for k, v in raw_params.items()}
    return obj["route"], params


def validate_mac(mac: str) -> bool:
    """Validate colon-separated MAC address (AA:BB:CC:DD:EE:FF)."""
    return bool(MAC_REGEX.match(mac.strip()))


def normalize_mac(mac: str) -> str:
    """Normalize valid MAC address to uppercase colon-separated form."""
    cleaned = mac.strip().replace("-", ":").upper()
    if not validate_mac(cleaned):
        raise ValueError(f"Invalid MAC address: {mac}")
    return cleaned


def validate_secret(secret: str) -> bool:
    """Validate agent Bearer secret format ^[A-Za-z0-9_-]{8,64}$."""
    return bool(SECRET_REGEX.match(secret))


def mask_url_secret(url: str) -> str:
    """Mask secret query parameter before logging pairing URLs."""
    return SECRET_URL_MASK_REGEX.sub(r"\1=***", url)


def build_wol_magic_packet(mac: str) -> bytes:
    """Build standard 102-byte Wake-on-LAN Magic Packet (6x 0xFF + 16x MAC)."""
    normalized = normalize_mac(mac)
    mac_bytes = bytes.fromhex(normalized.replace(":", ""))
    return b"\xff" * 6 + mac_bytes * 16


def send_wol_packets(
    mac: str,
    broadcast: str = "255.255.255.255",
    port: int = 9,
    repeat: int = 3,
) -> int:
    """Send Wake-on-LAN Magic Packet via UDP SO_BROADCAST (3x by default)."""
    if not (1 <= port <= 65535):
        raise ValueError(f"Invalid WoL port: {port}")
    packet = build_wol_magic_packet(mac)
    sent = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(repeat):
            sock.sendto(packet, (broadcast, port))
            sent += 1
    return sent
