"""
JARVIS OMEGA - Security Package
===============================
"""

from .anonymizer import (
    EntityType,
    Anonymizer,
    AnonymizationRule,
    AnonymizationResult,
    get_anonymizer,
    anonymize_text,
    anonymize_request,
    anonymize_dict,
)

from .multi_user_vault import (
    MultiUserVault,
    UserProfile,
    UserRole,
    AccessLevel,
    BiometricProfile,
    PartitionMetadata,
    AuditEntry,
    MasterKeyManager,
    UserPartition,
    CryptoEngine,
    get_vault,
    init_vault,
    shutdown_vault,
)

from .fortress_shield import (
    FortressShield,
    FirewallManager,
    ProcessWatchdog,
    NetworkMonitor,
    ThreatDetection,
    ThreatLevel,
    ThreatCategory,
    NetworkRule,
    get_fortress_shield,
    init_fortress_shield,
    shutdown_fortress_shield,
)

from .malware_sandbox import (
    MalwareSandbox,
    SandboxConfig,
    SandboxBackend,
    SandboxStatus,
    ExecutionResult,
    SandboxSession,
    DockerSandbox,
    E2BSandbox,
    FirecrackerSandbox,
    SubprocessSandbox,
    get_malware_sandbox,
    init_malware_sandbox,
    shutdown_malware_sandbox,
)

from .ghost_defense import (
    GhostDefense,
    CameraCapture,
    LocationTracker,
    DataWiper,
    BiosLock,
    GhostTrigger,
    TriggerSource,
    DefenseAction,
    DefenseResult,
    DefenseStatus,
    DeviceLocation,
    WipeReport,
    get_ghost_defense,
    init_ghost_defense,
    shutdown_ghost_defense,
)

from .biometric_lock import (
    BiometricLock,
    FaceRecognizer,
    VoiceprintVerifier,
    DeviceFingerprinter,
    PinManager,
    BiometricFactor,
    VerificationResult,
    FaceEmbedding,
    Voiceprint,
    DeviceFingerprint,
    BiometricTemplate,
    get_biometric_lock,
    init_biometric_lock,
    shutdown_biometric_lock,
)

__all__ = [
    # Anonymizer
    "EntityType",
    "Anonymizer",
    "AnonymizationRule",
    "AnonymizationResult",
    "get_anonymizer",
    "anonymize_text",
    "anonymize_request",
    "anonymize_dict",

    # Multi-User Vault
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

    # Fortress Shield
    "FortressShield",
    "FirewallManager",
    "ProcessWatchdog",
    "NetworkMonitor",
    "ThreatDetection",
    "ThreatLevel",
    "ThreatCategory",
    "NetworkRule",
    "get_fortress_shield",
    "init_fortress_shield",
    "shutdown_fortress_shield",

    # Malware Sandbox
    "MalwareSandbox",
    "SandboxConfig",
    "SandboxBackend",
    "SandboxStatus",
    "ExecutionResult",
    "SandboxSession",
    "DockerSandbox",
    "E2BSandbox",
    "FirecrackerSandbox",
    "SubprocessSandbox",
    "get_malware_sandbox",
    "init_malware_sandbox",
    "shutdown_malware_sandbox",

    # Ghost Defense
    "GhostDefense",
    "CameraCapture",
    "LocationTracker",
    "DataWiper",
    "BiosLock",
    "GhostTrigger",
    "TriggerSource",
    "DefenseAction",
    "DefenseResult",
    "DefenseStatus",
    "DeviceLocation",
    "WipeReport",
    "get_ghost_defense",
    "init_ghost_defense",
    "shutdown_ghost_defense",

    # Biometric Lock
    "BiometricLock",
    "FaceRecognizer",
    "VoiceprintVerifier",
    "DeviceFingerprinter",
    "PinManager",
    "BiometricFactor",
    "VerificationResult",
    "FaceEmbedding",
    "Voiceprint",
    "DeviceFingerprint",
    "BiometricTemplate",
    "get_biometric_lock",
    "init_biometric_lock",
    "shutdown_biometric_lock",
]