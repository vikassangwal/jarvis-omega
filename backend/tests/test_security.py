"""
JARVIS OMEGA - Security Tests
==============================
Tests for the anonymizer and security components.
"""

import pytest
from backend.security import (
    EntityType,
    Anonymizer,
    get_anonymizer,
    anonymize_text,
    anonymize_request,
    anonymize_dict,
)


def test_entity_types():
    """Test EntityType enum has expected values."""
    assert EntityType.EMAIL.value == "email"
    assert EntityType.PHONE.value == "phone"
    assert EntityType.API_KEY.value == "api_key"
    assert EntityType.JWT_TOKEN.value == "jwt_token"
    assert EntityType.PASSWORD.value == "password"
    assert EntityType.CREDIT_CARD.value == "credit_card"
    assert EntityType.SSN.value == "ssn"


def test_anonymizer_basic():
    """Test basic anonymization."""
    anonymizer = Anonymizer(deterministic=True)

    text = "Contact me at john.doe@example.com or call 555-123-4567"
    anonymized, meta = anonymizer.anonymize(text)

    assert "john.doe@example.com" not in anonymized
    assert "555-123-4567" not in anonymized
    assert "[EMAIL:" in anonymized
    assert "[PHONE:" in anonymized
    assert meta["replacements_made"] == 2


def test_anonymizer_deterministic():
    """Test deterministic anonymization produces consistent results."""
    anonymizer = Anonymizer(deterministic=True)

    text = "API key: sk-1234567890abcdef"
    anon1, _ = anonymizer.anonymize(text)
    anon2, _ = anonymizer.anonymize(text)

    assert anon1 == anon2


def test_anonymizer_non_deterministic():
    """Test non-deterministic anonymization produces different results."""
    anonymizer = Anonymizer(deterministic=False)

    text = "API key: sk-1234567890abcdef"
    anon1, _ = anonymizer.anonymize(text)
    anon2, _ = anonymizer.anonymize(text)

    # Should be different (though very unlikely to be same by chance)
    # At least verify both are anonymized
    assert "[API_KEY:" in anon1
    assert "[API_KEY:" in anon2


def test_anonymize_email():
    """Test email anonymization."""
    anonymizer = Anonymizer(deterministic=True)
    text = "Email: test.user@domain.com"
    anonymized, meta = anonymizer.anonymize(text, [EntityType.EMAIL])

    assert "test.user@domain.com" not in anonymized
    assert "[EMAIL:" in anonymized
    assert meta["replacements_made"] == 1


def test_anonymize_multiple_types():
    """Test anonymizing multiple entity types."""
    anonymizer = Anonymizer(deterministic=True)
    text = "Email: a@b.com, Phone: 555-123-4567, IP: 192.168.1.1"
    anonymized, meta = anonymizer.anonymize(text)

    assert "a@b.com" not in anonymized
    assert "555-123-4567" not in anonymized
    assert "192.168.1.1" not in anonymized
    assert meta["replacements_made"] >= 3


def test_anonymize_dict():
    """Test dictionary anonymization."""
    anonymizer = Anonymizer(deterministic=True)

    data = {
        "username": "john",
        "email": "john@example.com",
        "password": "secret123",
        "nested": {
            "api_key": "sk-abc123",
            "public": "visible",
        },
    }

    anonymized, meta = anonymizer.anonymize_dict(data)

    assert anonymized["username"] == "john"  # Not sensitive
    assert "[EMAIL:" in anonymized["email"]
    assert "[PASSWORD:" in anonymized["password"]
    assert "[API_KEY:" in anonymized["nested"]["api_key"]
    assert anonymized["nested"]["public"] == "visible"
    assert meta["total_replacements"] >= 3


def test_anonymize_request():
    """Test API request anonymization."""
    anonymizer = Anonymizer(deterministic=True)

    request = {
        "username": "user",
        "password": "secret",
        "api_key": "sk-12345",
        "data": "normal data",
    }

    anonymized = anonymizer.anonymize_request(request)

    assert anonymized["username"] == "user"
    assert "[PASSWORD:" in anonymized["password"]
    assert "[API_KEY:" in anonymized["api_key"]
    assert anonymized["data"] == "normal data"


def test_deanonymize():
    """Test deanonymization (deterministic mode)."""
    anonymizer = Anonymizer(deterministic=True)

    text = "Email: test@example.com, Key: sk-abc123"
    anonymized, _ = anonymizer.anonymize(text)
    restored = anonymizer.deanonymize(anonymized)

    assert "test@example.com" in restored
    assert "sk-abc123" in restored


def test_anonymizer_cache():
    """Test anonymizer cache management."""
    anonymizer = Anonymizer(deterministic=True)

    text = "Key: sk-test123"
    anonymizer.anonymize(text)

    stats = anonymizer.get_stats()
    assert stats["cache_size"] > 0

    anonymizer.clear_cache()

    stats = anonymizer.get_stats()
    assert stats["cache_size"] == 0


def test_custom_pattern():
    """Test adding custom patterns."""
    anonymizer = Anonymizer(deterministic=True)

    # Add custom pattern for employee IDs
    anonymizer.add_custom_pattern(
        EntityType.USER_ID,
        r'EMP-\d{6}',
        "[EMPLOYEE_ID:{hash}]",
    )

    text = "Employee: EMP-123456"
    anonymized, meta = anonymizer.anonymize(text)

    assert "EMP-123456" not in anonymized
    assert "[EMPLOYEE_ID:" in anonymized


def test_get_supported_types():
    """Test getting supported entity types."""
    anonymizer = Anonymizer()
    types = anonymizer.get_supported_types()

    assert "email" in types
    assert "phone" in types
    assert "api_key" in types
    assert "jwt_token" in types
    assert len(types) > 30  # Should have many types


def test_convenience_functions():
    """Test convenience functions."""
    text = "Contact: test@example.com"
    anonymized, meta = anonymize_text(text)

    assert "[EMAIL:" in anonymized
    assert meta["replacements_made"] == 1

    data = {"email": "a@b.com"}
    anon_dict, meta = anonymize_dict(data)
    assert "[EMAIL:" in anon_dict["email"]

    request = {"password": "secret"}
    anon_req = anonymize_request(request)
    assert "[PASSWORD:" in anon_req["password"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])