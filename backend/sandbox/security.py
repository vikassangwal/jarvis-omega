"""
JARVIS OMEGA - Sandbox Security Policies
Defines security policies for network, filesystem, and execution isolation
"""

import os
from dataclasses import dataclass, field
from typing import Optional
from enum import Enum


class NetworkMode(str, Enum):
    """Network access modes"""
    NONE = "none"           # No network access
    BRIDGE = "bridge"       # Bridge network (default Docker)
    HOST = "host"           # Host network (dangerous)
    CUSTOM = "custom"       # Custom network


@dataclass
class NetworkPolicy:
    """Network access policy"""
    mode: NetworkMode = NetworkMode.NONE
    allowed_domains: list[str] = field(default_factory=list)  # Domain allowlist
    blocked_domains: list[str] = field(default_factory=list)  # Domain blocklist
    allowed_ports: list[int] = field(default_factory=list)    # Port allowlist
    blocked_ports: list[int] = field(default_factory=lambda: [22, 23, 25, 53, 135, 139, 445, 1433, 3306, 3389, 5432, 5900, 6379, 8080, 9200, 27017])
    allow_dns: bool = False
    allow_localhost: bool = False
    custom_network: Optional[str] = None

    def to_docker_config(self) -> dict:
        """Convert to Docker host config"""
        if self.mode == NetworkMode.NONE:
            return {"network_mode": "none"}
        elif self.mode == NetworkMode.HOST:
            return {"network_mode": "host"}
        elif self.mode == NetworkMode.CUSTOM and self.custom_network:
            return {"network_mode": self.custom_network}
        else:
            return {"network_mode": "bridge"}

    def validate_request(self, domain: str, port: int) -> bool:
        """Validate if a network request is allowed"""
        # Check blocklist first
        if port in self.blocked_ports:
            return False
        for blocked in self.blocked_domains:
            if domain.endswith(blocked) or blocked in domain:
                return False

        # If allowlist is empty, allow all (except blocked)
        if not self.allowed_domains:
            return True

        # Check allowlist
        for allowed in self.allowed_domains:
            if domain.endswith(allowed) or allowed in domain:
                return True

        return False


class FilesystemMode(str, Enum):
    """Filesystem access modes"""
    READONLY = "readonly"       # Read-only rootfs
    READWRITE = "readwrite"     # Read-write rootfs
    TEMP_ONLY = "temp_only"     # Only /tmp writable
    VOLUME_ONLY = "volume_only" # Only mounted volumes writable


@dataclass
class FilesystemPolicy:
    """Filesystem access policy"""
    mode: FilesystemMode = FilesystemMode.READONLY
    allowed_read_paths: list[str] = field(default_factory=list)
    blocked_read_paths: list[str] = field(default_factory=lambda: [
        "/etc/passwd", "/etc/shadow", "/etc/sudoers",
        "/root", "/home", "/proc", "/sys", "/dev",
        "/var/run/docker.sock", "/var/lib/docker",
    ])
    allowed_write_paths: list[str] = field(default_factory=lambda: ["/tmp", "/workspace"])
    blocked_write_paths: list[str] = field(default_factory=lambda: [
        "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64",
        "/boot", "/dev", "/proc", "/sys", "/run", "/root",
    ])
    max_file_size: str = "100m"  # Max file size
    max_total_size: str = "1g"   # Max total disk usage
    no_exec: bool = True         # No execution from writable dirs
    no_suid: bool = True         # No SUID binaries
    no_devices: bool = True      # No device files

    def to_docker_config(self) -> dict:
        """Convert to Docker host config"""
        config = {
            "read_only": self.mode == FilesystemMode.READONLY,
        }

        if self.mode == FilesystemMode.TEMP_ONLY:
            config["tmpfs"] = {"/tmp": f"size={self.max_file_size},noexec,nosuid,nodev"}
        elif self.mode == FilesystemMode.VOLUME_ONLY:
            config["tmpfs"] = {"/tmp": f"size={self.max_file_size},noexec,nosuid,nodev"}

        return config

    def validate_read(self, path: str) -> bool:
        """Validate if read access is allowed"""
        # Check blocklist
        for blocked in self.blocked_read_paths:
            if path.startswith(blocked):
                return False

        # If allowlist is empty, allow all (except blocked)
        if not self.allowed_read_paths:
            return True

        # Check allowlist
        for allowed in self.allowed_read_paths:
            if path.startswith(allowed):
                return True

        return False

    def validate_write(self, path: str) -> bool:
        """Validate if write access is allowed"""
        norm = os.path.normpath(path).replace("\\", "/")
        if norm == "/":
            return False

        # Check specific dangerous directories first
        for blocked in self.blocked_write_paths:
            if norm == blocked or norm.startswith(blocked + "/"):
                return False

        # Check allowlist
        for allowed in self.allowed_write_paths:
            if norm == allowed or norm.startswith(allowed + "/"):
                return True

        return False


class Capability(str, Enum):
    """Linux capabilities"""
    # Dangerous capabilities (should be dropped)
    CAP_SYS_ADMIN = "SYS_ADMIN"
    CAP_SYS_RESOURCE = "SYS_RESOURCE"
    CAP_SYS_RAWIO = "SYS_RAWIO"
    CAP_SYS_MODULE = "SYS_MODULE"
    CAP_SYS_PACCT = "SYS_PACCT"
    CAP_SYS_NICE = "SYS_NICE"
    CAP_SYS_TIME = "SYS_TIME"
    CAP_SYS_TTY_CONFIG = "SYS_TTY_CONFIG"
    CAP_MKNOD = "MKNOD"
    CAP_AUDIT_WRITE = "AUDIT_WRITE"
    CAP_AUDIT_CONTROL = "AUDIT_CONTROL"
    CAP_MAC_OVERRIDE = "MAC_OVERRIDE"
    CAP_MAC_ADMIN = "MAC_ADMIN"
    CAP_SYSLOG = "SYSLOG"
    CAP_WAKE_ALARM = "WAKE_ALARM"
    CAP_BLOCK_SUSPEND = "BLOCK_SUSPEND"
    CAP_DAC_READ_SEARCH = "DAC_READ_SEARCH"
    CAP_DAC_OVERRIDE = "DAC_OVERRIDE"
    CAP_FOWNER = "FOWNER"
    CAP_FSETID = "FSETID"
    CAP_KILL = "KILL"
    CAP_SETGID = "SETGID"
    CAP_SETUID = "SETUID"
    CAP_SETPCAP = "SETPCAP"
    CAP_LINUX_IMMUTABLE = "LINUX_IMMUTABLE"
    CAP_NET_BIND_SERVICE = "NET_BIND_SERVICE"
    CAP_NET_BROADCAST = "NET_BROADCAST"
    CAP_NET_ADMIN = "NET_ADMIN"
    CAP_NET_RAW = "NET_RAW"
    CAP_IPC_LOCK = "IPC_LOCK"
    CAP_IPC_OWNER = "IPC_OWNER"
    CAP_SYS_CHROOT = "SYS_CHROOT"
    CAP_SYS_PTRACE = "SYS_PTRACE"
    CAP_SYS_BOOT = "SYS_BOOT"
    CAP_LEASE = "LEASE"

    # Potentially needed capabilities
    CAP_CHOWN = "CHOWN"
    CAP_SETFCAP = "SETFCAP"


@dataclass
class SecurityPolicy:
    """Comprehensive security policy for sandbox"""
    network: NetworkPolicy = field(default_factory=NetworkPolicy)
    filesystem: FilesystemPolicy = field(default_factory=FilesystemPolicy)
    drop_capabilities: list[str] = field(default_factory=lambda: ["ALL"])
    add_capabilities: list[str] = field(default_factory=list)
    security_options: list[str] = field(default_factory=lambda: [
        "no-new-privileges",
        "apparmor=docker-default",
    ])
    seccomp_profile: Optional[str] = None  # Path to seccomp profile
    apparmor_profile: str = "docker-default"
    user: str = "sandbox"
    user_namespace: bool = True
    pid_namespace: bool = True
    ipc_namespace: bool = True
    uts_namespace: bool = True
    cgroup_namespace: bool = True

    def to_docker_host_config(self) -> dict:
        """Convert to Docker host config"""
        return {
            **self.network.to_docker_config(),
            **self.filesystem.to_docker_config(),
            "cap_drop": self.drop_capabilities,
            "cap_add": self.add_capabilities,
            "security_opt": self.security_options,
            "user": self.user,
        }

    @classmethod
    def maximum_security(cls) -> "SecurityPolicy":
        """Maximum security policy (most restrictive)"""
        return cls(
            network=NetworkPolicy(mode=NetworkMode.NONE),
            filesystem=FilesystemPolicy(mode=FilesystemMode.READONLY),
            drop_capabilities=["ALL"],
            add_capabilities=[],
            security_options=["no-new-privileges", "apparmor=docker-default"],
            user="nobody",
        )

    @classmethod
    def development(cls) -> "SecurityPolicy":
        """Development policy (less restrictive)"""
        return cls(
            network=NetworkPolicy(mode=NetworkMode.BRIDGE, allow_dns=True, allow_localhost=True),
            filesystem=FilesystemPolicy(mode=FilesystemMode.READWRITE),
            drop_capabilities=["ALL"],
            add_capabilities=[],
            security_options=["no-new-privileges"],
            user="sandbox",
        )

    @classmethod
    def network_allowed(cls, allowed_domains: list[str]) -> "SecurityPolicy":
        """Policy with network access to specific domains"""
        return cls(
            network=NetworkPolicy(
                mode=NetworkMode.BRIDGE,
                allowed_domains=allowed_domains,
                allow_dns=True,
            ),
            filesystem=FilesystemPolicy(mode=FilesystemMode.READONLY),
            drop_capabilities=["ALL"],
            security_options=["no-new-privileges", "apparmor=docker-default"],
            user="sandbox",
        )