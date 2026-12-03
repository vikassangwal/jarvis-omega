"""
JARVIS OMEGA - Zero-Knowledge Data Anonymizer
==============================================
Zero-knowledge data masking engine for privacy-preserving cloud API queries.
Automatically strips and anonymizes PII before external API calls.

References:
- VISION-1.2 Privacy Core
- OpenAI/Anthropic privacy best practices
- GDPR/CCPA compliance patterns
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger("jarvis.security.anonymizer")


class EntityType(Enum):
    """Types of PII entities to detect and mask."""
    EMAIL = "email"
    PHONE = "phone"
    IP_ADDRESS = "ip_address"
    IPV6_ADDRESS = "ipv6_address"
    MAC_ADDRESS = "mac_address"
    CREDIT_CARD = "credit_card"
    SSN = "ssn"
    PASSPORT = "passport"
    DRIVER_LICENSE = "driver_license"
    API_KEY = "api_key"
    JWT_TOKEN = "jwt_token"
    PASSWORD = "password"
    PRIVATE_KEY = "private_key"
    ACCESS_TOKEN = "access_token"
    BEARER_TOKEN = "bearer_token"
    EMAIL_ADDRESS = "email_address"
    PHONE_NUMBER = "phone_number"
    IPV4_ADDRESS = "ipv4_address"
    IP_ADDRESS_V6 = "ipv6_address"
    URL = "url"
    FILE_PATH = "file_path"
    WINDOWS_PATH = "windows_path"
    UNIX_PATH = "unix_path"
    USERNAME = "username"
    PASSWORD_FIELD = "password_field"
    SECRET_KEY = "secret_key"
    API_TOKEN = "api_token"
    AUTH_TOKEN = "auth_token"
    SESSION_ID = "session_id"
    DEVICE_ID = "device_id"
    USER_ID = "user_id"
    ORGANIZATION_ID = "org_id"
    PROJECT_ID = "project_id"
    REFRESH_TOKEN = "refresh_token"
    JWT = "jwt"
    OAUTH_TOKEN = "oauth_token"
    BEARER = "bearer"
    AWS_KEY = "aws_key"
    AWS_SECRET = "aws_secret"
    GCP_KEY = "gcp_key"
    AZURE_KEY = "azure_key"
    GITHUB_TOKEN = "github_token"
    GITLAB_TOKEN = "gitlab_token"
    SLACK_TOKEN = "slack_token"
    DISCORD_TOKEN = "discord_token"
    TELEGRAM_TOKEN = "telegram_token"
    WEBHOOK_URL = "webhook_url"
    DATABASE_URL = "database_url"
    CONNECTION_STRING = "connection_string"
    PRIVATE_KEY_PEM = "private_key_pem"
    SSH_KEY = "ssh_key"
    RSA_KEY = "rsa_key"
    ECDSA_KEY = "ecdsa_key"
    ED25519_KEY = "ed25519_key"


@dataclass
class AnonymizationRule:
    """Rule for detecting and replacing a PII entity type."""
    entity_type: EntityType
    pattern: str
    replacement_template: str
    flags: int = 0
    validator: Optional[Callable[[str], bool]] = None
    priority: int = 0  # Higher priority = applied first


@dataclass
class AnonymizationResult:
    """Result of anonymization operation."""
    original_text: str
    anonymized_text: str
    entities_found: list[dict] = field(default_factory=list)
    replacements_made: int = 0
    hash_map: dict[str, str] = field(default_factory=dict)


class Anonymizer:
    """
    Zero-Knowledge Data Masking Engine.

    Automatically detects and masks PII before external API calls.
    Uses deterministic tokenization for consistent replacement across sessions.
    """

    # Pre-compiled regex patterns for common PII types
    PATTERNS: dict[EntityType, str] = {
        EntityType.EMAIL: r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b',
        EntityType.PHONE: r'(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b',
        EntityType.IPV4_ADDRESS: r'\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b',
        EntityType.IPV6_ADDRESS: r'\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b',
        EntityType.MAC_ADDRESS: r'\b([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})\b',
        EntityType.CREDIT_CARD: r'\b(?:\d{4}[-\s]?){3}\d{4}\b',
        EntityType.SSN: r'\b\d{3}-\d{2}-\d{4}\b',
        EntityType.PASSPORT: r'\b[A-Z]{1,2}\d{6,9}\b',
        EntityType.API_KEY: r'(?i)(?:api[_-]?key|apikey)[\s:=]+([A-Za-z0-9_.-]{6,})|\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{5,}\b',
        EntityType.JWT_TOKEN: r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b',
        EntityType.PASSWORD: r'(?i)(?:password|passwd|pwd)[\s:=]+([^\s,;]{4,})',
        EntityType.PRIVATE_KEY: r'-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----[\s\S]+?-----END (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----',
        EntityType.ACCESS_TOKEN: r'(?i)(?:access[_-]?token|accesstoken|auth[_-]?token|refresh[_-]?token)[\s:=]+([A-Za-z0-9_\-\.]{8,})',
        EntityType.BEARER_TOKEN: r'(?i)\bBearer\s+[A-Za-z0-9_\-\.=]{12,}',
        EntityType.URL: r'https?://[^\s<>"{}|\\^`\[\]]+',
        EntityType.FILE_PATH: r'(?:[A-Za-z]:\\|/[^/\s])(?:[^\\/\n\r\s]*/)*[^\\/\n\r\s]*',
        EntityType.WINDOWS_PATH: r'[A-Za-z]:(?:\\|/)[^\\/\n\r"<>|*?\s]*(?:(?:\\|/)[^\\/\n\r"<>|*?\s]*)*',
        EntityType.UNIX_PATH: r'(?<![A-Za-z0-9_:])(?:/[^/\s\[\]]+)+',
        EntityType.AWS_KEY: r'\bAKIA[0-9A-Z]{16}\b',
        EntityType.AWS_SECRET: r'(?<![A-Za-z0-9/+=])[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])',
        EntityType.GITHUB_TOKEN: r'\bgh[pousr]_[A-Za-z0-9_]{20,}\b',
        EntityType.GITLAB_TOKEN: r'\bglpat-[A-Za-z0-9_\-]{20,}\b',
        EntityType.SLACK_TOKEN: r'\bxox[baprs]-[A-Za-z0-9-]{10,48}\b',
        EntityType.DISCORD_TOKEN: r'\b[MN][A-Za-z\d]{23}\.[\w-]{6}\.[\w-]{27}\b',
        EntityType.DATABASE_URL: r'(?i)(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|rediss|amqp)://[^\s<>"\']+',
        EntityType.CONNECTION_STRING: r'(?i)(?:server|data source|database|uid|pwd|password)[=;][^;\n\r]+',
    }

    # Explicit matching priority so composite entities (URLs, DB URLs, keys, JWTs, emails)
    # are masked intact before sub-patterns like paths or raw tokens.
    PRIORITY_ORDER: list[EntityType] = [
        EntityType.PRIVATE_KEY,
        EntityType.DATABASE_URL,
        EntityType.URL,
        EntityType.JWT_TOKEN,
        EntityType.BEARER_TOKEN,
        EntityType.API_KEY,
        EntityType.ACCESS_TOKEN,
        EntityType.GITHUB_TOKEN,
        EntityType.GITLAB_TOKEN,
        EntityType.SLACK_TOKEN,
        EntityType.DISCORD_TOKEN,
        EntityType.AWS_KEY,
        EntityType.PASSWORD,
        EntityType.CONNECTION_STRING,
        EntityType.EMAIL,
        EntityType.IPV6_ADDRESS,
        EntityType.IPV4_ADDRESS,
        EntityType.MAC_ADDRESS,
        EntityType.CREDIT_CARD,
        EntityType.SSN,
        EntityType.PHONE,
        EntityType.PASSPORT,
        EntityType.AWS_SECRET,
        EntityType.WINDOWS_PATH,
        EntityType.FILE_PATH,
        EntityType.UNIX_PATH,
    ]

    # Dict keys whose raw string values must always be anonymized even without inline prefixes
    SENSITIVE_DICT_KEYS: dict[str, EntityType] = {
        "password": EntityType.PASSWORD,
        "password_confirm": EntityType.PASSWORD,
        "new_password": EntityType.PASSWORD,
        "current_password": EntityType.PASSWORD,
        "passwd": EntityType.PASSWORD,
        "pwd": EntityType.PASSWORD,
        "api_key": EntityType.API_KEY,
        "apikey": EntityType.API_KEY,
        "secret_key": EntityType.SECRET_KEY,
        "secret": EntityType.SECRET_KEY,
        "private_key": EntityType.PRIVATE_KEY,
        "access_token": EntityType.ACCESS_TOKEN,
        "refresh_token": EntityType.REFRESH_TOKEN,
        "auth_token": EntityType.AUTH_TOKEN,
        "bearer_token": EntityType.BEARER_TOKEN,
        "authorization": EntityType.AUTH_TOKEN,
        "authorization_header": EntityType.AUTH_TOKEN,
        "token": EntityType.API_TOKEN,
        "jwt": EntityType.JWT_TOKEN,
        "jwt_token": EntityType.JWT_TOKEN,
        "credit_card": EntityType.CREDIT_CARD,
        "card_number": EntityType.CREDIT_CARD,
        "cvv": EntityType.CREDIT_CARD,
        "cvc": EntityType.CREDIT_CARD,
        "ssn": EntityType.SSN,
        "social_security": EntityType.SSN,
        "passport": EntityType.PASSPORT,
        "driver_license": EntityType.DRIVER_LICENSE,
        "session_id": EntityType.SESSION_ID,
    }

    # Replacement templates
    REPLACEMENTS: dict[EntityType, str] = {
        EntityType.EMAIL: "[EMAIL:{hash}]",
        EntityType.PHONE: "[PHONE:{hash}]",
        EntityType.IPV4_ADDRESS: "[IPV4:{hash}]",
        EntityType.IPV6_ADDRESS: "[IPV6:{hash}]",
        EntityType.MAC_ADDRESS: "[MAC:{hash}]",
        EntityType.CREDIT_CARD: "[CREDIT_CARD:{hash}]",
        EntityType.SSN: "[SSN:{hash}]",
        EntityType.PASSPORT: "[PASSPORT:{hash}]",
        EntityType.DRIVER_LICENSE: "[DRIVER_LICENSE:{hash}]",
        EntityType.API_KEY: "[API_KEY:{hash}]",
        EntityType.JWT_TOKEN: "[JWT:{hash}]",
        EntityType.PASSWORD: "[PASSWORD:{hash}]",
        EntityType.PRIVATE_KEY: "[PRIVATE_KEY:{hash}]",
        EntityType.ACCESS_TOKEN: "[ACCESS_TOKEN:{hash}]",
        EntityType.BEARER_TOKEN: "[BEARER_TOKEN:{hash}]",
        EntityType.URL: "[URL:{hash}]",
        EntityType.FILE_PATH: "[FILE_PATH:{hash}]",
        EntityType.WINDOWS_PATH: "[WIN_PATH:{hash}]",
        EntityType.UNIX_PATH: "[UNIX_PATH:{hash}]",
        EntityType.SECRET_KEY: "[SECRET_KEY:{hash}]",
        EntityType.API_TOKEN: "[API_TOKEN:{hash}]",
        EntityType.AUTH_TOKEN: "[AUTH_TOKEN:{hash}]",
        EntityType.SESSION_ID: "[SESSION_ID:{hash}]",
        EntityType.DEVICE_ID: "[DEVICE_ID:{hash}]",
        EntityType.USER_ID: "[USER_ID:{hash}]",
        EntityType.ORGANIZATION_ID: "[ORG_ID:{hash}]",
        EntityType.PROJECT_ID: "[PROJECT_ID:{hash}]",
        EntityType.REFRESH_TOKEN: "[REFRESH_TOKEN:{hash}]",
        EntityType.OAUTH_TOKEN: "[OAUTH_TOKEN:{hash}]",
        EntityType.AWS_KEY: "[AWS_KEY:{hash}]",
        EntityType.AWS_SECRET: "[AWS_SECRET:{hash}]",
        EntityType.GITHUB_TOKEN: "[GITHUB_TOKEN:{hash}]",
        EntityType.GITLAB_TOKEN: "[GITLAB_TOKEN:{hash}]",
        EntityType.SLACK_TOKEN: "[SLACK_TOKEN:{hash}]",
        EntityType.DISCORD_TOKEN: "[DISCORD_TOKEN:{hash}]",
        EntityType.DATABASE_URL: "[DATABASE_URL:{hash}]",
        EntityType.CONNECTION_STRING: "[CONNECTION_STRING:{hash}]",
        EntityType.PRIVATE_KEY_PEM: "[PRIVATE_KEY:{hash}]",
        EntityType.SSH_KEY: "[SSH_KEY:{hash}]",
        EntityType.RSA_KEY: "[RSA_KEY:{hash}]",
        EntityType.ECDSA_KEY: "[ECDSA_KEY:{hash}]",
        EntityType.ED25519_KEY: "[ED25519_KEY:{hash}]",
    }

    def __init__(
        self,
        deterministic: bool = True,
        salt: str | None = None,
        ttl_seconds: int = 3600,
        persistence_path: str | Path | None = None,
        encryption_key: bytes | str | None = None,
    ):
        """
        Initialize the zero-knowledge anonymizer.

        Args:
            deterministic: If True, uses deterministic hashing for consistent replacement.
            salt: Optional salt for hashing. If None, generates a cryptographic random salt.
            ttl_seconds: Time-to-live in seconds for cached token entries.
            persistence_path: Deprecated legacy argument (ignored; zero PII retention).
            encryption_key: Deprecated legacy argument (ignored; zero PII retention).
        """
        self.deterministic = deterministic
        self._salt = salt if salt is not None else secrets.token_urlsafe(32)
        self._ttl_seconds = max(0, int(ttl_seconds))
        self._compiled_patterns: dict[EntityType, re.Pattern] = {}
        # Maps SHA-256 content_hash -> (opaque_replacement_token, expiry_ts); zero original PII retained.
        self._token_cache: dict[str, tuple[str, float]] = {}

        if persistence_path is not None or encryption_key is not None:
            logger.debug("Ignoring legacy persistence_path/encryption_key; zero PII retention enforced.")

        # Pre-compile patterns (copy class templates per instance so custom patterns don't mutate globally)
        self._replacements = dict(self.REPLACEMENTS)
        for entity_type, pattern in self.PATTERNS.items():
            try:
                self._compiled_patterns[entity_type] = re.compile(pattern, re.IGNORECASE)
            except re.error as e:
                logger.warning(f"Failed to compile pattern for {entity_type}: {e}")

    def _generate_token(self, original: str, entity_type: EntityType) -> str:
        """Generate an opaque, non-reversible token with zero original substrings."""
        if self.deterministic:
            hash_input = f"{self._salt}:{entity_type.value}:{original}"
            digest = hashlib.sha256(hash_input.encode("utf-8")).digest()
            token = base64.urlsafe_b64encode(digest[:9]).decode("ascii").rstrip("=")
        else:
            token = secrets.token_hex(6)

        return f"tok_{token}"

    def _get_replacement(self, match: str, entity_type: EntityType) -> str:
        """Get replacement placeholder for a matched entity using opaque tokens without retaining PII."""
        now = time.time()
        content_hash = hashlib.sha256(
            f"{entity_type.value}:{match}".encode("utf-8")
        ).hexdigest()[:32]

        if self.deterministic:
            cached = self._token_cache.get(content_hash)
            if cached is not None:
                replacement_token, expiry_ts = cached
                if now < expiry_ts:
                    return replacement_token
                del self._token_cache[content_hash]

        token = self._generate_token(match, entity_type)
        template = self._replacements.get(entity_type, f"[{entity_type.name}:{{hash}}]")
        replacement = template.format(hash=token) if "{hash}" in template else f"[{entity_type.name}:{token}]"

        if self.deterministic:
            self._token_cache[content_hash] = (replacement, now + self._ttl_seconds)

        return replacement

    def anonymize(self, text: str, entity_types: Optional[list[EntityType]] = None) -> tuple[str, dict]:
        """
        Anonymize PII in text.

        Args:
            text: Text to anonymize
            entity_types: Specific entity types to anonymize (None = all)

        Returns:
            Tuple of (anonymized_text, metadata_dict)
        """
        if not text:
            return text, {"entities_found": 0, "replacements_made": 0, "hash_map": {}}

        requested_types = list(dict.fromkeys(entity_types)) if entity_types else list(EntityType)
        priority_index = {et: idx for idx, et in enumerate(self.PRIORITY_ORDER)}
        sorted_types = sorted(
            [et for et in requested_types if et in self._compiled_patterns],
            key=lambda et: (priority_index.get(et, len(self.PRIORITY_ORDER)), -len(self.PATTERNS.get(et, ""))),
        )

        # Collect non-overlapping matches in priority order against the original text
        # so high-priority composite patterns (URL, DATABASE_URL, JWT, EMAIL) prevent
        # sub-pattern leaks and placeholders are never re-matched.
        accepted_spans: list[tuple[int, int, EntityType, str]] = []
        for entity_type in sorted_types:
            pattern = self._compiled_patterns.get(entity_type)
            if not pattern:
                continue
            for match in pattern.finditer(text):
                start, end = match.span()
                if start == end:
                    continue
                if any(not (end <= a_start or start >= a_end) for a_start, a_end, _, _ in accepted_spans):
                    continue
                accepted_spans.append((start, end, entity_type, match.group(0)))

        accepted_spans.sort(key=lambda item: item[0])

        chunks: list[str] = []
        cursor = 0
        call_hash_map: dict[str, str] = {}
        entities_anonymized: list[str] = []

        for start, end, entity_type, matched_value in accepted_spans:
            chunks.append(text[cursor:start])
            replacement = self._get_replacement(matched_value, entity_type)
            chunks.append(replacement)
            call_hash_map[replacement] = matched_value
            if entity_type.value not in entities_anonymized:
                entities_anonymized.append(entity_type.value)
            cursor = end

        chunks.append(text[cursor:])
        anonymized = "".join(chunks)

        return anonymized, {
            "original_length": len(text),
            "anonymized_length": len(anonymized),
            "replacements_made": len(accepted_spans),
            "entities_anonymized": entities_anonymized,
            "hash_map": call_hash_map,
        }

    def anonymize_dict(self, data: dict, fields: Optional[list[str]] = None) -> tuple[dict, dict]:
        """
        Anonymize specific fields in a dictionary.

        Args:
            data: Dictionary to anonymize
            fields: Specific fields to anonymize (None = all string fields)

        Returns:
            Tuple of (anonymized_dict, metadata)
        """
        result: dict[str, Any] = {}
        metadata: dict[str, Any] = {"fields_anonymized": [], "total_replacements": 0}
        fields_set = set(fields) if fields else None

        for key, value in data.items():
            key_lower = str(key).lower()
            is_sensitive_key = key_lower in self.SENSITIVE_DICT_KEYS

            if fields_set is not None and key not in fields_set and not isinstance(value, (dict, list)):
                result[key] = value
                continue

            if isinstance(value, str):
                anonymized, meta = self.anonymize(value)
                if meta["replacements_made"] > 0:
                    result[key] = anonymized
                    metadata["fields_anonymized"].append(key)
                    metadata["total_replacements"] += meta["replacements_made"]
                elif value and (is_sensitive_key or (fields_set is not None and key in fields_set)):
                    entity_type = self.SENSITIVE_DICT_KEYS.get(key_lower, EntityType.SECRET_KEY)
                    result[key] = self._get_replacement(value, entity_type)
                    metadata["fields_anonymized"].append(key)
                    metadata["total_replacements"] += 1
                else:
                    result[key] = value
            elif isinstance(value, dict):
                result[key], sub_meta = self.anonymize_dict(value, fields=fields)
                if sub_meta["total_replacements"] > 0:
                    metadata["fields_anonymized"].extend([f"{key}.{f}" for f in sub_meta["fields_anonymized"]])
                    metadata["total_replacements"] += sub_meta["total_replacements"]
            elif isinstance(value, list):
                new_list = []
                for item in value:
                    if isinstance(item, dict):
                        anon_item, sub_meta = self.anonymize_dict(item, fields=fields)
                        new_list.append(anon_item)
                        metadata["total_replacements"] += sub_meta["total_replacements"]
                    elif isinstance(item, str):
                        anon_item, sub_meta = self.anonymize(item)
                        new_list.append(anon_item)
                        metadata["total_replacements"] += sub_meta["replacements_made"]
                    else:
                        new_list.append(item)
                result[key] = new_list
            else:
                result[key] = value

        return result, metadata

    def anonymize_request(self, request_data: dict, sensitive_fields: Optional[list[str]] = None) -> dict:
        """
        Anonymize an API request before sending to external services.

        Args:
            request_data: Request payload
            sensitive_fields: Fields to force-anonymize

        Returns:
            Anonymized request data
        """
        default_sensitive = [
            "password", "password_confirm", "new_password", "current_password",
            "api_key", "apikey", "secret_key", "secret", "token", "access_token",
            "refresh_token", "authorization", "authorization_header", "bearer_token",
            "private_key", "credit_card", "card_number", "cvv", "cvc", "ssn",
            "social_security", "passport", "driver_license", "license_number",
            "tax_id", "ein", "routing_number", "account_number", "bank_account",
            "iban", "swift", "jwt", "jwt_token", "auth_token", "session_id",
            "device_id", "user_id", "org_id", "project_id",
        ]

        sensitive_fields = sensitive_fields or default_sensitive

        return self.anonymize_dict(request_data, fields=sensitive_fields)[0]

    def deanonymize(self, text: str, hash_map: Optional[dict[str, str]] = None) -> str:
        """
        Restore original values from anonymized text using an explicit caller-supplied hash_map.
        Returns text unchanged if hash_map is None or empty.
        """
        if not text or not hash_map:
            return text

        result = text
        for token in sorted(hash_map.keys(), key=len, reverse=True):
            result = result.replace(token, hash_map[token])

        return result

    def clear_expired(self) -> int:
        """Remove expired entries from the token cache and return the count removed."""
        now = time.time()
        expired_keys = [
            key for key, (_, expiry_ts) in self._token_cache.items()
            if expiry_ts <= now
        ]
        for key in expired_keys:
            del self._token_cache[key]
        return len(expired_keys)

    def clear_cache(self) -> None:
        """Clear token cache."""
        self._token_cache.clear()

    def get_stats(self) -> dict:
        """Get anonymizer statistics."""
        return {
            "cache_size": len(self._token_cache),
            "reverse_cache_size": 0,
            "ttl_seconds": self._ttl_seconds,
            "patterns_loaded": len(self._compiled_patterns),
            "supported_entity_types": [et.value for et in EntityType],
        }

    def add_custom_pattern(
        self,
        entity_type: EntityType,
        pattern: str,
        replacement: str | None = None,
        validator: Optional[Callable[[str], bool]] = None,
    ) -> None:
        """Add a custom PII detection pattern."""
        try:
            self._compiled_patterns[entity_type] = re.compile(pattern, re.IGNORECASE)
            if replacement:
                self._replacements[entity_type] = replacement
            logger.info(f"Added custom pattern for {entity_type.value}")
        except re.error as e:
            logger.error(f"Invalid regex pattern for {entity_type}: {e}")
            raise

    def get_supported_types(self) -> list[str]:
        """Get list of supported entity types."""
        return [et.value for et in EntityType]


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

_default_anonymizer: Optional[Anonymizer] = None

def get_anonymizer(deterministic: bool = True) -> Anonymizer:
    """Get or create default anonymizer instance."""
    global _default_anonymizer
    if _default_anonymizer is None:
        _default_anonymizer = Anonymizer(deterministic=deterministic)
    return _default_anonymizer


def anonymize_text(text: str, deterministic: bool = True) -> tuple[str, dict]:
    """Quick anonymize text using default anonymizer."""
    return get_anonymizer(deterministic).anonymize(text)


def anonymize_request(data: dict, sensitive_fields: Optional[list[str]] = None) -> dict:
    """Anonymize API request data."""
    return get_anonymizer().anonymize_request(data, sensitive_fields)


def anonymize_dict(data: dict, fields: Optional[list[str]] = None) -> tuple[dict, dict]:
    """Anonymize dictionary fields."""
    return get_anonymizer().anonymize_dict(data, fields)


# =============================================================================
# EXPORTS
# =============================================================================

__all__ = [
    "EntityType",
    "Anonymizer",
    "AnonymizationRule",
    "AnonymizationResult",
    "get_anonymizer",
    "anonymize_text",
    "anonymize_request",
    "anonymize_dict",
]