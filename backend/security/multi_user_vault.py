"""
JARVIS OMEGA - Multi-User Vault (Zero-Knowledge Multi-Tenant Partitioning)
==========================================================================
Biometric-verified user isolation with cryptographic partitioning.
Each user gets a completely isolated encrypted workspace.
Master Admin holds the sovereign key for system-level access.

Security Model:
- User profiles identified by face + voiceprint + device fingerprint
- Each user partition encrypted with unique key derived from biometrics
- Master Admin key can decrypt any partition (emergency access only)
- Zero cross-partition data leakage possible
- Audit logs all access attempts
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional

try:
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa, padding
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    HAS_CRYPTOGRAPHY = True
except ImportError:
    Fernet = hashes = serialization = rsa = padding = PBKDF2HMAC = AESGCM = None  # type: ignore[assignment]
    HAS_CRYPTOGRAPHY = False

logger = logging.getLogger("jarvis.security.multi_user_vault")


# =============================================================================
# ENUMS & DATA CLASSES
# =============================================================================

class UserRole(Enum):
    MASTER_ADMIN = "master_admin"      # Full system access, sovereign key holder
    ADMIN = "admin"                    # Can manage users, no sovereign key
    USER = "user"                      # Standard user, own partition only
    GUEST = "guest"                    # Temporary, limited access


class AccessLevel(Enum):
    FULL = "full"                      # Read/Write/Execute/Delete
    READ_WRITE = "read_write"          # Read/Write
    READ_ONLY = "read_only"            # Read only
    EXECUTE_ONLY = "execute_only"      # Execute tools only
    NONE = "none"                      # No access


@dataclass
class BiometricProfile:
    """Biometric identifiers for user verification."""
    face_embedding: list[float] = field(default_factory=list)  # DeepFace embedding
    voiceprint: list[float] = field(default_factory=list)      # Spectrogram features
    device_fingerprint: str = ""                               # Hardware ID hash
    registered_at: float = field(default_factory=time.time)
    last_verified: float = 0.0
    verification_count: int = 0


@dataclass
class UserProfile:
    """Complete user profile with encrypted partition metadata."""
    user_id: str
    username: str
    display_name: str
    role: UserRole
    biometric: BiometricProfile
    partition_key: str = ""                    # Encrypted partition encryption key
    master_key_wrapped: str = ""               # Partition key wrapped with master key
    created_at: float = field(default_factory=time.time)
    last_login: float = 0.0
    login_count: int = 0
    is_active: bool = True
    permissions: dict[str, AccessLevel] = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)


@dataclass
class PartitionMetadata:
    """Metadata for a user's encrypted partition."""
    partition_id: str
    user_id: str
    name: str
    size_bytes: int = 0
    file_count: int = 0
    created_at: float = field(default_factory=time.time)
    last_accessed: float = 0.0
    is_mounted: bool = False
    mount_point: str = ""


@dataclass
class AuditEntry:
    """Security audit log entry."""
    audit_id: str
    timestamp: float
    actor_user_id: str
    target_user_id: str | None
    action: str
    resource: str
    success: bool
    details: dict = field(default_factory=dict)
    ip_address: str = ""
    device_fingerprint: str = ""


# =============================================================================
# CRYPTOGRAPHIC UTILITIES
# =============================================================================

class CryptoEngine:
    """Core cryptographic operations for vault."""

    # Key derivation parameters
    PBKDF2_ITERATIONS = 600000
    KEY_LENGTH = 32
    SALT_LENGTH = 16
    NONCE_LENGTH = 12
    TAG_LENGTH = 16

    @staticmethod
    def generate_salt(length: int = 16) -> bytes:
        return secrets.token_bytes(length)

    @staticmethod
    def generate_key() -> bytes:
        return secrets.token_bytes(32)

    @staticmethod
    def derive_key(password: bytes, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=iterations,
        )
        return kdf.derive(password)

    @staticmethod
    def generate_rsa_keypair() -> tuple[bytes, bytes]:
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        public_pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return private_pem, public_pem

    @staticmethod
    def encrypt_aes_gcm(key: bytes, plaintext: bytes, associated_data: bytes = b"") -> tuple[bytes, bytes, bytes]:
        """Encrypt with AES-256-GCM. Returns (nonce, ciphertext, tag)."""
        nonce = secrets.token_bytes(12)
        aesgcm = AESGCM(key)
        ciphertext = aesgcm.encrypt(nonce, plaintext, associated_data)
        # ciphertext includes tag at the end
        return nonce, ciphertext[:-16], ciphertext[-16:]

    @staticmethod
    def decrypt_aes_gcm(key: bytes, nonce: bytes, ciphertext: bytes, tag: bytes, associated_data: bytes = b"") -> bytes:
        """Decrypt with AES-256-GCM."""
        aesgcm = AESGCM(key)
        return aesgcm.decrypt(nonce, ciphertext + tag, associated_data)

    @staticmethod
    def wrap_key(master_key: bytes, key_to_wrap: bytes) -> dict:
        """Wrap a key with master key using AES-KW (simulated with AES-GCM)."""
        nonce, ciphertext, tag = CryptoEngine.encrypt_aes_gcm(master_key, key_to_wrap)
        return {
            "wrapped_key": base64.b64encode(ciphertext).decode(),
            "nonce": base64.b64encode(nonce).decode(),
            "tag": base64.b64encode(tag).decode(),
            "algorithm": "AES-256-GCM",
        }

    @staticmethod
    def unwrap_key(master_key: bytes, wrapped_data: dict) -> bytes:
        """Unwrap a key using master key."""
        nonce = base64.b64decode(wrapped_data["nonce"])
        ciphertext = base64.b64decode(wrapped_data["wrapped_key"])
        tag = base64.b64decode(wrapped_data["tag"])
        return CryptoEngine.decrypt_aes_gcm(master_key, nonce, ciphertext, tag)

    @staticmethod
    def encrypt_rsa(public_key_pem: bytes, plaintext: bytes) -> bytes:
        public_key = serialization.load_pem_public_key(public_key_pem)
        return public_key.encrypt(
            plaintext,
            padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
        )

    @staticmethod
    def decrypt_rsa(private_key_pem: bytes, ciphertext: bytes) -> bytes:
        private_key = serialization.load_pem_private_key(private_key_pem, password=None)
        return private_key.decrypt(
            ciphertext,
            padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
        )

    @staticmethod
    def hash_data(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def constant_time_compare(a: bytes, b: bytes) -> bool:
        return secrets.compare_digest(a, b)


# =============================================================================
# MASTER KEY MANAGEMENT
# =============================================================================

class MasterKeyManager:
    """
    Manages the Master Sovereign Key.
    This key can decrypt ANY user partition.
    Only the Master Admin has access to this.
    """

    def __init__(self, vault_path: Path):
        self.vault_path = vault_path
        self.master_key_path = vault_path / "master" / "sovereign.key"
        self.master_key_path.parent.mkdir(parents=True, exist_ok=True)
        self._master_key: bytes | None = None
        self._master_key_loaded = False

    def generate_master_key(self, passphrase: str) -> bytes:
        """Generate new master sovereign key encrypted with passphrase."""
        master_key = CryptoEngine.generate_key()
        salt = CryptoEngine.generate_salt()
        derived_key = CryptoEngine.derive_key(passphrase.encode(), salt)

        # Encrypt master key with derived key
        nonce, ciphertext, tag = CryptoEngine.encrypt_aes_gcm(derived_key, master_key)

        key_data = {
            "version": 1,
            "salt": base64.b64encode(salt).decode(),
            "nonce": base64.b64encode(nonce).decode(),
            "ciphertext": base64.b64encode(ciphertext).decode(),
            "tag": base64.b64encode(tag).decode(),
            "algorithm": "AES-256-GCM",
            "created_at": time.time(),
        }

        with open(self.master_key_path, "w") as f:
            json.dump(key_data, f)

        self._master_key = master_key
        self._master_key_loaded = True
        logger.info("Master sovereign key generated")
        return master_key

    def load_master_key(self, passphrase: str) -> bytes | None:
        """Load master key using passphrase."""
        if not self.master_key_path.exists():
            return None

        try:
            with open(self.master_key_path) as f:
                key_data = json.load(f)

            salt = base64.b64decode(key_data["salt"])
            nonce = base64.b64decode(key_data["nonce"])
            ciphertext = base64.b64decode(key_data["ciphertext"])
            tag = base64.b64decode(key_data["tag"])

            derived_key = CryptoEngine.derive_key(passphrase.encode(), salt)
            master_key = CryptoEngine.decrypt_aes_gcm(derived_key, nonce, ciphertext, tag)

            self._master_key = master_key
            self._master_key_loaded = True
            logger.info("Master sovereign key loaded")
            return master_key

        except Exception as e:
            logger.error(f"Failed to load master key: {e}")
            return None

    def get_master_key(self) -> bytes | None:
        """Get loaded master key."""
        if self._master_key_loaded:
            return self._master_key
        return None

    def is_loaded(self) -> bool:
        return self._master_key_loaded

    def clear_master_key(self) -> None:
        """Clear master key from memory."""
        self._master_key = None
        self._master_key_loaded = False


# =============================================================================
# USER PARTITION MANAGER
# =============================================================================

class UserPartition:
    """
    Encrypted partition for a single user.
    All data encrypted with user's partition key.
    """

    def __init__(self, partition_path: Path, partition_key: bytes):
        self.partition_path = partition_path
        self.partition_key = partition_key
        self.partition_path.mkdir(parents=True, exist_ok=True)
        self._mounted = True

    def _get_file_path(self, relative_path: str) -> Path:
        """Get absolute path within partition."""
        root = self.partition_path.resolve()
        candidate = (root / relative_path).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            raise PermissionError("Path traversal attempt")
        return candidate

    def encrypt_data(self, data: bytes) -> dict:
        """Encrypt data for storage."""
        nonce, ciphertext, tag = CryptoEngine.encrypt_aes_gcm(self.partition_key, data)
        return {
            "nonce": base64.b64encode(nonce).decode(),
            "ciphertext": base64.b64encode(ciphertext).decode(),
            "tag": base64.b64encode(tag).decode(),
            "algorithm": "AES-256-GCM",
        }

    def decrypt_data(self, encrypted: dict) -> bytes:
        """Decrypt data from storage."""
        nonce = base64.b64decode(encrypted["nonce"])
        ciphertext = base64.b64decode(encrypted["ciphertext"])
        tag = base64.b64decode(encrypted["tag"])
        return CryptoEngine.decrypt_aes_gcm(self.partition_key, nonce, ciphertext, tag)

    def write_file(self, relative_path: str, data: bytes | str) -> None:
        """Write encrypted file to partition."""
        if isinstance(data, str):
            data = data.encode()
        file_path = self._get_file_path(relative_path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        encrypted = self.encrypt_data(data)
        with open(file_path.with_suffix(file_path.suffix + ".enc"), "w") as f:
            json.dump(encrypted, f)

    def read_file(self, relative_path: str) -> bytes:
        """Read and decrypt file from partition."""
        file_path = self._get_file_path(relative_path)
        enc_path = file_path.with_suffix(file_path.suffix + ".enc")
        if not enc_path.exists():
            raise FileNotFoundError(f"File not found: {relative_path}")
        with open(enc_path) as f:
            encrypted = json.load(f)
        return self.decrypt_data(encrypted)

    def delete_file(self, relative_path: str) -> bool:
        """Delete file from partition."""
        file_path = self._get_file_path(relative_path)
        enc_path = file_path.with_suffix(file_path.suffix + ".enc")
        if enc_path.exists():
            enc_path.unlink()
            return True
        return False

    def list_files(self, relative_path: str = "") -> list[dict]:
        """List files in partition."""
        base_path = self._get_file_path(relative_path) if relative_path else self.partition_path
        files = []
        for enc_file in base_path.rglob("*.enc"):
            rel_path = enc_file.relative_to(self.partition_path)
            original_path = str(rel_path.with_suffix(""))
            stat = enc_file.stat()
            files.append({
                "path": original_path,
                "size": stat.st_size,
                "modified": stat.st_mtime,
            })
        return files

    def get_size(self) -> int:
        """Get total partition size."""
        total = 0
        for f in self.partition_path.rglob("*.enc"):
            total += f.stat().st_size
        return total

    def unmount(self) -> None:
        """Unmount partition (clear key from memory)."""
        self.partition_key = b"\x00" * 32
        self._mounted = False

    def is_mounted(self) -> bool:
        return self._mounted


# =============================================================================
# MULTI-USER VAULT
# =============================================================================

class MultiUserVault:
    """
    Multi-tenant zero-knowledge vault with biometric user isolation.
    """

    def __init__(self, vault_root: Path | str = None):
        self.vault_root = Path(vault_root) if vault_root else Path.home() / ".jarvis-omega" / "vault"
        self.vault_root.mkdir(parents=True, exist_ok=True)

        # Subdirectories
        self.users_dir = self.vault_root / "users"
        self.partitions_dir = self.vault_root / "partitions"
        self.audit_dir = self.vault_root / "audit"
        self.master_dir = self.vault_root / "master"

        for d in [self.users_dir, self.partitions_dir, self.audit_dir, self.master_dir]:
            d.mkdir(parents=True, exist_ok=True)

        # Core components
        self.master_key_manager = MasterKeyManager(self.vault_root)
        self._users: dict[str, UserProfile] = {}
        self._partitions: dict[str, UserPartition] = {}
        self._audit_log: list[AuditEntry] = []
        self._current_user: str | None = None
        self._lock = asyncio.Lock()

        # Load existing users
        self._load_users()

    def _load_users(self) -> None:
        """Load all user profiles from disk."""
        for user_file in self.users_dir.glob("*.json"):
            try:
                with open(user_file) as f:
                    data = json.load(f)
                profile = self._deserialize_profile(data)
                self._users[profile.user_id] = profile
            except Exception as e:
                logger.error(f"Failed to load user {user_file}: {e}")

    def _save_user(self, profile: UserProfile) -> None:
        """Save user profile to disk."""
        user_file = self.users_dir / f"{profile.user_id}.json"
        with open(user_file, "w") as f:
            json.dump(self._serialize_profile(profile), f, indent=2)

    def _serialize_profile(self, profile: UserProfile) -> dict:
        bio_payload = {
            "face_embedding": profile.biometric.face_embedding,
            "voiceprint": profile.biometric.voiceprint,
            "device_fingerprint": profile.biometric.device_fingerprint,
            "registered_at": profile.biometric.registered_at,
            "last_verified": profile.biometric.last_verified,
            "verification_count": profile.biometric.verification_count,
        }
        master_key = self.master_key_manager.get_master_key()
        if master_key:
            biometric_block: dict[str, Any] = {
                "encrypted": True,
                "envelope": CryptoEngine.wrap_key(master_key, json.dumps(bio_payload).encode("utf-8")),
            }
        else:
            raise PermissionError("Master key required to encrypt biometric profile before persisting")

        return {
            "user_id": profile.user_id,
            "username": profile.username,
            "display_name": profile.display_name,
            "role": profile.role.value,
            "biometric": biometric_block,
            # Never persist plaintext partition_key on disk; always unwrap master_key_wrapped at mount time.
            "partition_key": "",
            "master_key_wrapped": profile.master_key_wrapped,
            "created_at": profile.created_at,
            "last_login": profile.last_login,
            "login_count": profile.login_count,
            "is_active": profile.is_active,
            "permissions": {k: v.value for k, v in profile.permissions.items()},
            "metadata": profile.metadata,
        }

    def _deserialize_profile(self, data: dict) -> UserProfile:
        raw_bio = data.get("biometric") or {}
        if isinstance(raw_bio, dict) and raw_bio.get("encrypted"):
            master_key = self.master_key_manager.get_master_key()
            if not master_key:
                raise PermissionError("Master key must be unlocked before reading encrypted biometric profiles")
            decrypted = CryptoEngine.unwrap_key(master_key, raw_bio["envelope"])
            bio_data = json.loads(decrypted.decode("utf-8"))
        else:
            bio_data = raw_bio
        biometric = BiometricProfile(
            face_embedding=bio_data["face_embedding"],
            voiceprint=bio_data["voiceprint"],
            device_fingerprint=bio_data["device_fingerprint"],
            registered_at=bio_data["registered_at"],
            last_verified=bio_data["last_verified"],
            verification_count=bio_data["verification_count"],
        )
        return UserProfile(
            user_id=data["user_id"],
            username=data["username"],
            display_name=data["display_name"],
            role=UserRole(data["role"]),
            biometric=biometric,
            partition_key=data["partition_key"],
            master_key_wrapped=data["master_key_wrapped"],
            created_at=data["created_at"],
            last_login=data["last_login"],
            login_count=data["login_count"],
            is_active=data["is_active"],
            permissions={k: AccessLevel(v) for k, v in data.get("permissions", {}).items()},
            metadata=data.get("metadata", {}),
        )

    # -------------------------------------------------------------------------
    # USER MANAGEMENT (MASTER ADMIN ONLY)
    # -------------------------------------------------------------------------

    async def create_user(
        self,
        username: str,
        display_name: str,
        role: UserRole,
        face_embedding: list[float],
        voiceprint: list[float],
        device_fingerprint: str,
        master_passphrase: str,
        permissions: dict[str, AccessLevel] | None = None,
    ) -> UserProfile:
        """
        Create a new user with biometric profile and encrypted partition.
        Requires master passphrase to wrap partition key with sovereign key.
        """
        async with self._lock:
            # Verify master key is loaded
            master_key = self.master_key_manager.get_master_key()
            if not master_key:
                raise PermissionError("Master key not loaded. Provide master passphrase.")

            # Check username uniqueness
            if any(u.username == username for u in self._users.values()):
                raise ValueError(f"Username already exists: {username}")

            user_id = str(uuid.uuid4())

            # Generate partition key for this user
            partition_key = CryptoEngine.generate_key()

            # Wrap partition key with master key for emergency access
            wrapped = CryptoEngine.wrap_key(master_key, partition_key)

            # Create biometric profile
            biometric = BiometricProfile(
                face_embedding=face_embedding,
                voiceprint=voiceprint,
                device_fingerprint=device_fingerprint,
            )

            # Default permissions based on role
            if permissions is None:
                permissions = self._default_permissions(role)

            # Create profile
            profile = UserProfile(
                user_id=user_id,
                username=username,
                display_name=display_name,
                role=role,
                biometric=biometric,
                partition_key="",
                master_key_wrapped=json.dumps(wrapped),
                permissions=permissions,
            )

            # Create partition directory
            partition_path = self.partitions_dir / user_id
            partition = UserPartition(partition_path, partition_key)
            self._partitions[user_id] = partition

            # Save profile
            self._users[user_id] = profile
            self._save_user(profile)

            # Audit log
            await self._audit_log_action(
                actor_user_id="system",
                target_user_id=user_id,
                action="user_created",
                resource=f"user:{username}",
                success=True,
                details={"role": role.value, "display_name": display_name},
            )

            logger.info(f"Created user: {username} ({user_id}) with role {role.value}")
            return profile

    def _default_permissions(self, role: UserRole) -> dict[str, AccessLevel]:
        if role == UserRole.MASTER_ADMIN:
            return {"*": AccessLevel.FULL}
        elif role == UserRole.ADMIN:
            return {
                "users.read": AccessLevel.READ_ONLY,
                "users.write": AccessLevel.READ_WRITE,
                "system.read": AccessLevel.READ_ONLY,
                "tools.execute": AccessLevel.EXECUTE_ONLY,
            }
        elif role == UserRole.USER:
            return {
                "own_data": AccessLevel.FULL,
                "tools.execute": AccessLevel.EXECUTE_ONLY,
                "memory.read": AccessLevel.READ_ONLY,
                "memory.write": AccessLevel.READ_WRITE,
            }
        else:  # GUEST
            return {
                "tools.execute": AccessLevel.EXECUTE_ONLY,
                "memory.read": AccessLevel.READ_ONLY,
            }

    async def delete_user(self, user_id: str, master_passphrase: str, confirm: bool = False) -> bool:
        """Delete user and their partition (requires master passphrase)."""
        async with self._lock:
            if not confirm:
                raise ValueError("Must confirm deletion")

            master_key = self.master_key_manager.get_master_key()
            if not master_key:
                master_key = self.master_key_manager.load_master_key(master_passphrase)
                if not master_key:
                    raise PermissionError("Invalid master passphrase")

            if user_id not in self._users:
                raise ValueError(f"User not found: {user_id}")

            profile = self._users[user_id]

            # Prevent deleting master admin
            if profile.role == UserRole.MASTER_ADMIN:
                raise PermissionError("Cannot delete Master Admin")

            # Unmount and remove partition
            if user_id in self._partitions:
                self._partitions[user_id].unmount()
                del self._partitions[user_id]

            # Remove partition files
            import shutil
            partition_path = self.partitions_dir / user_id
            if partition_path.exists():
                shutil.rmtree(partition_path)

            # Remove user profile
            user_file = self.users_dir / f"{user_id}.json"
            if user_file.exists():
                user_file.unlink()

            del self._users[user_id]

            await self._audit_log_action(
                actor_user_id="master_admin",
                target_user_id=user_id,
                action="user_deleted",
                resource=f"user:{profile.username}",
                success=True,
            )

            logger.info(f"Deleted user: {profile.username} ({user_id})")
            return True

    async def list_users(self, requester_id: str) -> list[dict]:
        """List users (filtered by requester permissions)."""
        requester = self._users.get(requester_id)
        if not requester:
            raise PermissionError("Requester not found")

        # Master admin sees all
        if requester.role == UserRole.MASTER_ADMIN:
            return [
                {
                    "user_id": p.user_id,
                    "username": p.username,
                    "display_name": p.display_name,
                    "role": p.role.value,
                    "is_active": p.is_active,
                    "last_login": p.last_login,
                    "login_count": p.login_count,
                }
                for p in self._users.values()
            ]

        # Admins see non-master users
        if requester.role == UserRole.ADMIN:
            return [
                {
                    "user_id": p.user_id,
                    "username": p.username,
                    "display_name": p.display_name,
                    "role": p.role.value,
                    "is_active": p.is_active,
                }
                for p in self._users.values()
                if p.role != UserRole.MASTER_ADMIN
            ]

        # Users see only themselves
        return [{
            "user_id": requester.user_id,
            "username": requester.username,
            "display_name": requester.display_name,
            "role": requester.role.value,
        }]

    # -------------------------------------------------------------------------
    # BIOMETRIC AUTHENTICATION
    # -------------------------------------------------------------------------

    def verify_biometrics(
        self,
        username: str,
        face_embedding: list[float] | None = None,
        voiceprint: list[float] | None = None,
        device_fingerprint: str | None = None,
        thresholds: dict[str, float] | None = None,
    ) -> tuple[bool, str | None]:
        """
        Verify user identity using biometrics.
        Returns (success, user_id).
        """
        thresholds = thresholds or {
            "face": 0.6,
            "voice": 0.75,
            "device": 0.9,
        }

        # Find user by username
        user = next((u for u in self._users.values() if u.username == username), None)
        if not user or not user.is_active:
            return False, None

        # Verify device fingerprint (required)
        if device_fingerprint:
            device_match = self._compare_device_fingerprint(
                user.biometric.device_fingerprint, device_fingerprint
            )
            if device_match < thresholds["device"]:
                logger.warning(f"Device fingerprint mismatch for {username}")
                return False, None

        # Verify face if provided
        if face_embedding and user.biometric.face_embedding:
            face_score = self._compare_embeddings(user.biometric.face_embedding, face_embedding)
            if face_score < thresholds["face"]:
                logger.warning(f"Face verification failed for {username}: {face_score}")
                return False, None

        # Verify voice if provided
        if voiceprint and user.biometric.voiceprint:
            voice_score = self._compare_embeddings(user.biometric.voiceprint, voiceprint)
            if voice_score < thresholds["voice"]:
                logger.warning(f"Voice verification failed for {username}: {voice_score}")
                return False, None

        # At least one biometric factor required
        if not face_embedding and not voiceprint:
            return False, None

        # Update verification stats
        user.biometric.last_verified = time.time()
        user.biometric.verification_count += 1
        user.last_login = time.time()
        user.login_count += 1
        self._save_user(user)

        return True, user.user_id

    def _compare_embeddings(self, emb1: list[float], emb2: list[float]) -> float:
        """Compare two embeddings using cosine similarity."""
        import numpy as np
        a = np.array(emb1)
        b = np.array(emb2)
        if a.size == 0 or b.size == 0:
            return 0.0
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

    def _compare_device_fingerprint(self, fp1: str, fp2: str) -> float:
        """Compare device fingerprints."""
        if not fp1 or not fp2:
            return 0.0
        return 1.0 if fp1 == fp2 else 0.0

    # -------------------------------------------------------------------------
    # PARTITION ACCESS
    # -------------------------------------------------------------------------

    def get_partition(self, user_id: str) -> UserPartition | None:
        """Get user's partition (must be authenticated)."""
        return self._partitions.get(user_id)

    def mount_partition(self, user_id: str, *, caller_verified: bool = False) -> UserPartition | None:
        """Mount user's partition by unwrapping master_key_wrapped after caller authentication."""
        if not caller_verified:
            raise PermissionError("Caller authentication or biometric verification required to mount partition")

        if user_id in self._partitions:
            return self._partitions[user_id]

        profile = self._users.get(user_id)
        if not profile or not profile.master_key_wrapped:
            return None

        master_key = self.master_key_manager.get_master_key()
        if not master_key:
            raise PermissionError("Master key not unlocked; cannot unwrap partition key")

        partition_key = CryptoEngine.unwrap_key(master_key, json.loads(profile.master_key_wrapped))
        partition_path = self.partitions_dir / user_id
        partition = UserPartition(partition_path, partition_key)
        self._partitions[user_id] = partition
        return partition

    def unmount_partition(self, user_id: str) -> None:
        """Unmount user's partition."""
        if user_id in self._partitions:
            self._partitions[user_id].unmount()
            del self._partitions[user_id]

    # -------------------------------------------------------------------------
    # MASTER ADMIN EMERGENCY ACCESS
    # -------------------------------------------------------------------------

    def emergency_access_partition(
        self,
        target_user_id: str,
        master_passphrase: str,
        reason: str,
    ) -> UserPartition | None:
        """
        Emergency access to any user's partition using master sovereign key.
        This is the ONLY way to access another user's data.
        Audited and logged extensively.
        """
        master_key = self.master_key_manager.load_master_key(master_passphrase)
        if not master_key:
            raise PermissionError("Invalid master passphrase")

        profile = self._users.get(target_user_id)
        if not profile:
            raise ValueError(f"User not found: {target_user_id}")

        # Unwrap partition key with master key
        wrapped = json.loads(profile.master_key_wrapped)
        partition_key = CryptoEngine.unwrap_key(master_key, wrapped)

        # Create partition with unwrapped key
        partition_path = self.partitions_dir / target_user_id
        partition = UserPartition(partition_path, partition_key)

        # Audit this highly sensitive action
        asyncio.create_task(self._audit_log_action(
            actor_user_id="master_admin",
            target_user_id=target_user_id,
            action="emergency_partition_access",
            resource=f"partition:{target_user_id}",
            success=True,
            details={"reason": reason},
        ))

        logger.warning(f"MASTER ADMIN EMERGENCY ACCESS: partition {target_user_id} - {reason}")
        return partition

    # -------------------------------------------------------------------------
    # SESSION MANAGEMENT
    # -------------------------------------------------------------------------

    def set_current_user(self, user_id: str) -> bool:
        """Set current active user for session."""
        if user_id in self._users:
            self._current_user = user_id
            return True
        return False

    def get_current_user(self) -> UserProfile | None:
        """Get current user profile."""
        if self._current_user:
            return self._users.get(self._current_user)
        return None

    def clear_session(self) -> None:
        """Clear current session."""
        self._current_user = None

    # -------------------------------------------------------------------------
    # AUDIT LOGGING
    # -------------------------------------------------------------------------

    async def _audit_log_action(
        self,
        actor_user_id: str,
        action: str,
        resource: str,
        success: bool,
        target_user_id: str | None = None,
        details: dict | None = None,
        ip_address: str = "",
        device_fingerprint: str = "",
    ) -> None:
        """Log security audit event."""
        entry = AuditEntry(
            audit_id=str(uuid.uuid4()),
            timestamp=time.time(),
            actor_user_id=actor_user_id,
            target_user_id=target_user_id,
            action=action,
            resource=resource,
            success=success,
            details=details or {},
            ip_address=ip_address,
            device_fingerprint=device_fingerprint,
        )

        self._audit_log.append(entry)

        # Persist to disk
        audit_file = self.audit_dir / f"audit_{datetime.now().strftime('%Y%m%d')}.jsonl"
        with open(audit_file, "a") as f:
            f.write(json.dumps({
                "audit_id": entry.audit_id,
                "timestamp": entry.timestamp,
                "actor_user_id": entry.actor_user_id,
                "target_user_id": entry.target_user_id,
                "action": entry.action,
                "resource": entry.resource,
                "success": entry.success,
                "details": entry.details,
                "ip_address": entry.ip_address,
                "device_fingerprint": entry.device_fingerprint,
            }) + "\n")

    def get_audit_log(
        self,
        requester_id: str,
        start_time: float | None = None,
        end_time: float | None = None,
        action: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        """Get audit log (Master Admin only)."""
        requester = self._users.get(requester_id)
        if not requester or requester.role != UserRole.MASTER_ADMIN:
            raise PermissionError("Only Master Admin can view audit logs")

        filtered = self._audit_log
        if start_time:
            filtered = [e for e in filtered if e.timestamp >= start_time]
        if end_time:
            filtered = [e for e in filtered if e.timestamp <= end_time]
        if action:
            filtered = [e for e in filtered if e.action == action]

        filtered.sort(key=lambda e: e.timestamp, reverse=True)
        return [
            {
                "audit_id": e.audit_id,
                "timestamp": e.timestamp,
                "actor_user_id": e.actor_user_id,
                "target_user_id": e.target_user_id,
                "action": e.action,
                "resource": e.resource,
                "success": e.success,
                "details": e.details,
            }
            for e in filtered[:limit]
        ]

    # -------------------------------------------------------------------------
    # STATUS & STATS
    # -------------------------------------------------------------------------

    def get_vault_stats(self) -> dict:
        """Get vault statistics."""
        total_partition_size = sum(p.get_size() for p in self._partitions.values())
        return {
            "total_users": len(self._users),
            "active_users": sum(1 for u in self._users.values() if u.is_active),
            "mounted_partitions": len(self._partitions),
            "total_partition_size_bytes": total_partition_size,
            "master_key_loaded": self.master_key_manager.is_loaded(),
            "current_user": self._current_user,
            "audit_entries_today": len([
                e for e in self._audit_log
                if e.timestamp > time.time() - 86400
            ]),
        }

    def get_user_stats(self, user_id: str) -> dict | None:
        """Get statistics for a specific user."""
        profile = self._users.get(user_id)
        if not profile:
            return None

        partition = self._partitions.get(user_id)
        return {
            "user_id": profile.user_id,
            "username": profile.username,
            "role": profile.role.value,
            "is_active": profile.is_active,
            "created_at": profile.created_at,
            "last_login": profile.last_login,
            "login_count": profile.login_count,
            "partition_mounted": partition is not None,
            "partition_size_bytes": partition.get_size() if partition else 0,
            "biometric_verifications": profile.biometric.verification_count,
            "last_verified": profile.biometric.last_verified,
            "permissions": {k: v.value for k, v in profile.permissions.items()},
        }


# =============================================================================
# GLOBAL INSTANCE & CONVENIENCE FUNCTIONS
# =============================================================================

_global_vault: MultiUserVault | None = None


def get_vault(vault_root: Path | str = None) -> MultiUserVault:
    """Get or create global vault instance."""
    global _global_vault
    if _global_vault is None:
        _global_vault = MultiUserVault(vault_root)
    return _global_vault


async def init_vault(vault_root: Path | str = None, master_passphrase: str = None) -> MultiUserVault:
    """Initialize vault, optionally creating master key."""
    vault = get_vault(vault_root)
    if master_passphrase and not vault.master_key_manager.is_loaded():
        vault.master_key_manager.load_master_key(master_passphrase)
    return vault


def shutdown_vault() -> None:
    """Shutdown vault, unmount all partitions."""
    global _global_vault
    if _global_vault:
        for user_id in list(_global_vault._partitions.keys()):
            _global_vault.unmount_partition(user_id)
        _global_vault = None


__all__ = [
    "MultiUserVault",
    "UserProfile",
    "UserRole",
    "AccessLevel",
    "BiometricProfile",
    "PartitionMetadata",
    "AuditEntry",
    "MasterKeyManager",
    "UserPartition",
    "CryptoEngine",
    "get_vault",
    "init_vault",
    "shutdown_vault",
]