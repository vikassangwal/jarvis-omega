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
import uuid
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
        EntityType.EMAIL: r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
        EntityType.PHONE: r'(\+?1?[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b',
        EntityType.IPV4_ADDRESS: r'\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b',
        EntityType.IPV6_ADDRESS: r'\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\b',
        EntityType.MAC_ADDRESS: r'\b([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})\b',
        EntityType.CREDIT_CARD: r'\b(?:\d{4}[-\s]?){3}\d{4}\b',
        EntityType.SSN: r'\b\d{3}-\d{2}-\d{4}\b',
        EntityType.PASSPORT: r'\b[A-Z]{1,2}\d{6,9}\b',
        EntityType.API_KEY: r'(?i)(api[_-]?key|apikey)[\s:=]+([A-Za-z0-9_-]{20,})',
        EntityType.JWT_TOKEN: r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',
        EntityType.PASSWORD: r'(?i)(password|passwd|pwd)[\s:=]+([^\s]{8,})',
        EntityType.PRIVATE_KEY: r'-----BEGIN (RSA|EC|DSA|OPENSSH) PRIVATE KEY-----[\s\S]+?-----END (RSA|EC|DSA|OPENSSH) PRIVATE KEY-----',
        EntityType.ACCESS_TOKEN: r'(?i)(access[_-]?token|accesstoken)[\s:=]+([A-Za-z0-9_\-\.]{20,})',
        EntityType.BEARER_TOKEN: r'Bearer\s+[A-Za-z0-9_\-\.]{20,}',
        EntityType.URL: r'https?://[^\s<>"{}|\\^`\[\]]+',
        EntityType.FILE_PATH: r'(?:[A-Za-z]:\\|/[^/])(?:[^\\/\n\r]*/)*[^\\/\n\r]*',
        EntityType.WINDOWS_PATH: r'[A-Za-z]:(?:\\|/)[^\\/\n\r"<>|*?]*',
        EntityType.UNIX_PATH: r'(?:/[^/ ]*)+/[^/ ]*',
        EntityType.AWS_KEY: r'AKIA[0-9A-Z]{16}',
        EntityType.AWS_SECRET: r'[A-Za-z0-9/+=]{40}',
        EntityType.GITHUB_TOKEN: r'gh[ps]_[A-Za-z0-9]{36}',
        EntityType.GITLAB_TOKEN: r'glpat-[A-Za-z0-9_\-]{20,}',
        EntityType.SLACK_TOKEN: r'xox[baprs]-[A-Za-z0-9-]{10,48}',
        EntityType.DISCORD_TOKEN: r'[MN][A-Za-z\d]{23}\.[\w-]{6}\.[\w-]{27}',
        EntityType.DATABASE_URL: r'(?i)(postgres|mysql|mongodb|redis)://[^\s]+',
        EntityType.CONNECTION_STRING: r'(?i)(server|data source|database|uid|pwd|password)[=;][^;]+',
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

    def __init__(self, deterministic: bool = True, salt: str | None = None):
        """
        Initialize the anonymizer.

        Args:
            deterministic: If True, uses deterministic hashing for consistent replacement.
            salt: Optional salt for hashing. If None, uses a fixed internal salt.
        """
        self.deterministic = deterministic
        self._salt = salt or "jarvis-omega-anonymizer-salt-v1"
        self._compiled_patterns: dict[EntityType, re.Pattern] = {}
        self._token_cache: dict[str, str] = {}  # original -> token mapping
        self._reverse_cache: dict[str, str] = {}  # token -> original mapping

        # Pre-compile patterns
        for entity_type, pattern in self.PATTERNS.items():
            try:
                self._compiled_patterns[entity_type] = re.compile(pattern, re.IGNORECASE)
            except re.error as e:
                logger.warning(f"Failed to compile pattern for {entity_type}: {e}")

    def _generate_token(self, original: str, entity_type: EntityType) -> str:
        """Generate a deterministic or random token for the original value."""
        if self.deterministic:
            # Deterministic hash-based token
            hash_input = f"{self._salt}:{entity_type.value}:{original}"
            hash_bytes = hashlib.sha256(hash_input.encode()).digest()[:8]
            token = base64.urlsafe_b64encode(hash_bytes).decode().rstrip('=')
        else:
            # Random UUID-based token
            token = str(uuid.uuid4())[:16]

        return f"[{original[:4]}...{token}]"

    def _get_replacement(self, match: str, entity_type: EntityType) -> str:
        """Get replacement token for a matched entity."""
        cache_key = f"{entity_type.value}:{match}"

        if self.deterministic and cache_key in self._token_cache:
            return self._token_cache[cache_key]

        token = self._generate_token(match, entity_type)
        replacement = self.REPLACEMENTS.get(entity_type, "[REDACTED:{hash}]").format(hash=match[:8])

        # Store in cache for consistent replacement
        self._token_cache[match] = token
        self._reverse_cache[token] = match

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
            return text, {"entities_found": 0, "replacements": 0}

        entity_types = entity_types or list(EntityType)
        original_text = text
        anonymized = text
        entities_found = []
        replacements = 0

        # Sort entity types by pattern length (longer first to avoid partial matches)
        sorted_types = sorted(
            [et for et in entity_types if et in self._compiled_patterns],
            key=lambda et: len(self.PATTERNS.get(et, "")),
            reverse=True
        )

        for entity_type in sorted_types:
            pattern = self._compiled_patterns.get(entity_type)
            if not pattern:
                continue

            def replace_func(match):
                nonlocal replacements
                original = match.group(0)
                replacement = self._get_replacement(match.group(0), entity_type)
                return replacement

            # Find all matches first
            matches = list(self._compiled_patterns[entity_type].finditer(text))
            if matches:
                # Replace from end to start to maintain positions
                for match in reversed(matches):
                    start, end = match.span()
                    replacement = self._get_replacement(match.group(0), entity_type)
                    text = text[:start] + replacement + text[end:]
                    replacements += 1

        return text, {
            "original_length": len(original_text),
            "anonymized_length": len(text),
            "replacements_made": replacements,
            "entities_anonymized": list(set(
                et.value for et in entity_types
                if et in self._compiled_patterns and self._compiled_patterns[et].search(original_text)
            ))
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
        result = {}
        metadata = {"fields_anonymized": [], "total_replacements": 0}

        for key, value in data.items():
            if fields and key not in fields:
                result[key] = value
                continue

            if isinstance(value, str):
                anonymized, meta = self.anonymize(value)
                if meta["replacements_made"] > 0:
                    result[key] = anonymized
                    metadata["fields_anonymized"].append(key)
                    metadata["total_replacements"] += meta["replacements_made"]
                else:
                    result[key] = value
            elif isinstance(value, dict):
                result[key], sub_meta = self.anonymize_dict(value)
                if sub_meta["total_replacements"] > 0:
                    metadata["fields_anonymized"].extend([f"{key}.{f}" for f in sub_meta["fields_anonymized"]])
                    metadata["total_replacements"] += sub_meta["total_replacements"]
            elif isinstance(value, list):
                new_list = []
                for item in value:
                    if isinstance(item, dict):
                        anon_item, sub_meta = self.anonymize_dict(item)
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
        # Default sensitive fields for common API requests
        default_sensitive = [
            "password", "password_confirm", "new_password", "current_password",
            "api_key", "api_key", "secret_key", "secret", "token", "access_token",
            "refresh_token", "authorization", "authorization_header", "bearer_token",
            "api_key", "secret_key", "private_key", "secret", "password",
            "credit_card", "card_number", "cvv", "cvc", "ssn", "social_security",
            "passport", "driver_license", "license_number", "tax_id", "ein",
            "routing_number", "account_number", "bank_account", "iban", "swift",
            "private_key", "secret_key", "access_token", "refresh_token",
            "jwt", "jwt_token", "auth_token", "bearer_token", "session_id",
            "device_id", "user_id", "org_id", "project_id", "api_key"
        ]

        sensitive_fields = sensitive_fields or default_sensitive

        return self.anonymize_dict(request_data, fields=sensitive_fields)[0]

    def deanonymize(self, text: str) -> str:
        """
        Attempt to restore original values from anonymized text.
        Only works with deterministic mode and available cache.
        """
        result = text
        # Sort by token length descending to avoid partial replacements
        sorted_tokens = sorted(self._reverse_cache.keys(), key=len, reverse=True)

        for token in sorted_tokens:
            original = self._reverse_cache[token]
            result = result.replace(token, original)

        return result

    def clear_cache(self) -> None:
        """Clear token caches."""
        self._token_cache.clear()
        self._reverse_cache.clear()

    def get_stats(self) -> dict:
        """Get anonymizer statistics."""
        return {
            "cache_size": len(self._token_cache),
            "reverse_cache_size": len(self._reverse_cache),
            "patterns_loaded": len(self._compiled_patterns),
            "supported_entity_types": [et.value for et in EntityType],
        }

    def add_custom_pattern(self, entity_type: EntityType, pattern: str, replacement: str | None = None, validator: Optional[Callable[[str], bool]] = None) -> None:
        """Add a custom PII detection pattern."""
        try:
            self._compiled_patterns[entity_type] = re.compile(pattern, re.IGNORECASE)
            if replacement:
                self.REPLACEMENTS[entity_type] = replacement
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
    "anonymize_dict",
]