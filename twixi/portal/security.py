"""Security helpers for the Twixi Web Portal: scrypt passwords, opaque tokens, CSRF, rate limits, SSRF checks."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import time
from collections import defaultdict, deque
from threading import Lock
from urllib.parse import urlparse


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a 16-byte random salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
    except ValueError:
        return False
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected))
    return hmac.compare_digest(derived, expected)


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def mask_secret(secret: str) -> str:
    """Return a non-reversible masked hint for display, never revealing full secrets."""
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 6:
        return "••••"
    return f"••••{s[-4:]}"


def is_loopback_host(host_header: str) -> bool:
    """Allow only loopback Host headers to block DNS rebinding."""
    if not host_header:
        return False
    raw = host_header.strip().lower()
    if raw.startswith("[::1]"):
        return True
    hostname = raw.split(":", 1)[0]
    return hostname in {"127.0.0.1", "localhost", "testserver"}


def is_loopback_origin(origin: str) -> bool:
    """Verify Origin/Referer belongs to loopback HTTP/HTTPS."""
    if not origin:
        return False
    parsed = urlparse(origin.strip())
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1", "testserver"}


def validate_service_url(url: str, *, allow_private_loopback: bool = True) -> tuple[bool, str]:
    """Validate HTTP(S) service URLs while blocking metadata IPs and unsafe schemes."""
    raw = (url or "").strip()
    if not raw:
        return False, "Service URL cannot be empty."
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        return False, "Only http:// or https:// URLs are allowed."
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "Service URL must include a hostname."
    if host in {"169.254.169.254", "metadata.google.internal"}:
        return False, "Link-local metadata hosts are blocked."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast:
            return False, "Link-local or multicast IP addresses are blocked."
        if not allow_private_loopback and (ip.is_private or ip.is_loopback):
            return False, "Private network addresses are blocked."
    except ValueError:
        pass
    return True, raw


class SlidingRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for auth endpoints."""

    def __init__(self, max_attempts: int = 12, window_s: float = 60.0):
        self.max_attempts = max_attempts
        self.window_s = window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_s
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_attempts:
                return False
            q.append(now)
            return True
