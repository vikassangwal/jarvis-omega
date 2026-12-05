"""
JARVIS OMEGA - Outbound Network Guard, SSRF Defense & Secret Redaction
=======================================================================
Validates external URLs against SSRF, DNS rebinding, private/link-local/metadata IPs,
and unsafe redirect chains, and scrubs secrets/tokens from errors and audit logs.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from typing import Iterable, Optional
from urllib.parse import urljoin, urlparse

_BLOCKED_HOSTNAMES: frozenset[str] = frozenset({
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
})

_BLOCKED_HOST_SUFFIXES: tuple[str, ...] = (
    ".local",
    ".internal",
    ".localhost",
    ".localdomain",
    ".arpa",
)

_METADATA_IPS: frozenset[str] = frozenset({
    "169.254.169.254",
    "169.254.170.2",
    "100.100.100.200",
    "fd00:ec2::254",
})

_ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})

# Sensitive patterns scrubbed from logs, alerts, and user-visible error messages
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(https?://)([^:/@\s]+):([^/@\s]+)@", re.IGNORECASE), r"\1[REDACTED]:[REDACTED]@"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(Basic\s+)[A-Za-z0-9+/=]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(bot)\d{6,}:[A-Za-z0-9_-]{12,}"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|glpat|xoxb|xoxp|AIza)[A-Za-z0-9\-_]{12,}\b"), "[REDACTED_TOKEN]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED_JWT]"),
)


class SSRFBlockedError(PermissionError):
    """Raised when an outbound network target violates SSRF / network policy."""


@dataclass
class ValidatedURL:
    """Result of validating an outbound URL and resolving its candidate IPs."""

    url: str
    scheme: str
    hostname: str
    port: int
    resolved_ips: list[str] = field(default_factory=list)
    is_local_network: bool = False


def redact_secrets(text: str | None) -> str:
    """Scrub URL credentials, API keys, bearer tokens, bot secrets, and JWTs."""
    if not text:
        return ""
    scrubbed = str(text)
    for pattern, replacement in _SECRET_PATTERNS:
        scrubbed = pattern.sub(replacement, scrubbed)
    return scrubbed


def _unwrap_ip(raw_ip: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Parse an IP string (stripping zone IDs and unwrapping ::ffff:, NAT64, and 6to4 IPv4).”"""
    clean = raw_ip.split("%", 1)[0].strip("[]")
    addr = ipaddress.ip_address(clean)
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return addr.ipv4_mapped
        if addr.sixtofour is not None:
            return addr.sixtofour
        # NAT64 well-known prefix 64:ff9b::/96 embeds IPv4 in the low 32 bits
        if addr in ipaddress.ip_network("64:ff9b::/96"):
            return ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
    return addr


def is_restricted_ip(raw_ip: str, *, allow_private_non_metadata: bool = False) -> tuple[bool, str]:
    """
    Determine whether an IP address is restricted.

    Even when ``allow_private_non_metadata=True``, cloud metadata addresses
    (169.254.169.254, fd00:ec2::254, link-local) remain unconditionally blocked.
    """
    try:
        ip = _unwrap_ip(raw_ip)
    except ValueError:
        return True, f"Invalid IP address: {raw_ip!r}"

    if str(ip) in _METADATA_IPS or ip.is_link_local:
        return True, f"Cloud metadata / link-local IP blocked: {ip}"

    if ip.is_multicast or ip.is_unspecified:
        return True, f"Unspecified or multicast IP blocked: {ip}"

    if allow_private_non_metadata:
        return False, ""

    if ip.is_loopback:
        return True, f"Loopback address blocked: {ip}"
    if ip.is_private:
        return True, f"Private network address blocked: {ip}"
    if ip.is_reserved:
        return True, f"Reserved address blocked: {ip}"
    # CGNAT 100.64.0.0/10
    if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):
        return True, f"Shared CGNAT address blocked: {ip}"
    if not ip.is_global:
        return True, f"Non-global address blocked: {ip}"

    return False, ""


def _resolve_hostname_ips(hostname: str, port: int) -> list[str]:
    """Resolve all unique A/AAAA IP addresses for hostname."""
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    ips: list[str] = []
    seen: set[str] = set()
    for _family, _type, _proto, _canon, sockaddr in infos:
        ip_str = str(sockaddr[0]).split("%", 1)[0]
        if ip_str not in seen:
            seen.add(ip_str)
            ips.append(ip_str)
    return ips


def validate_outbound_url(
    url: str,
    *,
    allow_local: bool = False,
    resolve_dns: bool = True,
    allowed_schemes: Iterable[str] = _ALLOWED_SCHEMES,
    pinned_ips: Optional[set[str]] = None,
) -> ValidatedURL:
    """
    Validate an outbound URL before issuing any HTTP/webhook/browser request.

    Prevents:
    - Non-HTTP(S) schemes (file://, gopher://, ftp://, javascript:)
    - Embedded credentials in URLs
    - Hostnames targeting localhost / .internal / cloud metadata
    - Direct loopback, private, link-local, CGNAT, multicast, or IPv4-mapped IPv6 IPs
    - DNS responses resolving to restricted IPs or drifting across DNS rebinding checks
    """
    raw = (url or "").strip()
    if not raw:
        raise SSRFBlockedError("URL cannot be empty")
    if any(ch in raw for ch in ("\r", "\n", "\x00")):
        raise SSRFBlockedError("URL contains forbidden control characters")

    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    allowed_set = {s.lower() for s in allowed_schemes}
    if scheme not in allowed_set:
        raise SSRFBlockedError(f"Disallowed URL scheme '{scheme or '<none>'}'")

    if parsed.username or parsed.password:
        raise SSRFBlockedError("Embedded URL credentials are not allowed")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFBlockedError("URL must include a hostname")

    port = parsed.port or (443 if scheme == "https" else 80)
    if port < 1 or port > 65535:
        raise SSRFBlockedError(f"Invalid URL port: {port}")

    # Always block cloud metadata hostnames even if local network access is permitted
    if hostname in {"metadata", "metadata.google.internal", "metadata.goog", "instance-data"}:
        raise SSRFBlockedError(f"Blocked metadata hostname: {hostname}")

    if not allow_local:
        if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(_BLOCKED_HOST_SUFFIXES):
            raise SSRFBlockedError(f"Blocked internal/local hostname: {hostname}")

    # Direct IP literal check
    is_literal_ip = False
    resolved_ips: list[str] = []
    try:
        lit = _unwrap_ip(hostname)
        is_literal_ip = True
        blocked, reason = is_restricted_ip(str(lit), allow_private_non_metadata=allow_local)
        if blocked:
            raise SSRFBlockedError(reason)
        resolved_ips = [str(lit)]
    except ValueError:
        is_literal_ip = False

    if not is_literal_ip and resolve_dns:
        try:
            resolved_ips = _resolve_hostname_ips(hostname, port)
        except socket.gaierror as exc:
            raise SSRFBlockedError(f"DNS resolution failed for host '{hostname}': {exc}") from exc

        if not resolved_ips:
            raise SSRFBlockedError(f"No IP addresses resolved for host '{hostname}'")

        for ip_str in resolved_ips:
            blocked, reason = is_restricted_ip(ip_str, allow_private_non_metadata=allow_local)
            if blocked:
                raise SSRFBlockedError(f"DNS resolved '{hostname}' -> {reason}")

        # DNS rebinding guard: if previous resolved set was provided, verify overlap & safety
        if pinned_ips is not None and not pinned_ips.intersection(resolved_ips):
            raise SSRFBlockedError(
                f"Potential DNS rebinding detected for '{hostname}': IPs changed between checks"
            )

    local_flag = any(is_restricted_ip(ip, allow_private_non_metadata=False)[0] for ip in resolved_ips)
    return ValidatedURL(
        url=raw,
        scheme=scheme,
        hostname=hostname,
        port=port,
        resolved_ips=resolved_ips,
        is_local_network=local_flag,
    )


def validate_redirect_target(
    current_url: str,
    location_header: str,
    *,
    allow_local: bool = False,
    resolve_dns: bool = True,
) -> ValidatedURL:
    """Resolve and SSRF-validate an HTTP redirect Location header."""
    next_url = urljoin(current_url, (location_header or "").strip())
    return validate_outbound_url(next_url, allow_local=allow_local, resolve_dns=resolve_dns)


__all__ = [
    "SSRFBlockedError",
    "ValidatedURL",
    "is_restricted_ip",
    "redact_secrets",
    "validate_outbound_url",
    "validate_redirect_target",
]
