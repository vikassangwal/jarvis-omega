"""
JARVIS OMEGA - GitHub Authentication
Supports token, OAuth, and GitHub App authentication
"""

import os
import base64
import hmac
import hashlib
import time
try:
    import jwt
    HAS_JWT = True
except ImportError:
    jwt = None  # type: ignore[assignment]
    HAS_JWT = False
from typing import Optional
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class AuthType(str, Enum):
    """GitHub authentication types"""
    TOKEN = "token"           # Personal Access Token
    OAUTH = "oauth"           # OAuth 2.0
    APP = "app"               # GitHub App
    GITHUB_ACTIONS = "github_actions"  # GitHub Actions token


@dataclass
class GitHubAuth:
    """GitHub authentication configuration"""
    type: AuthType = AuthType.TOKEN
    token: Optional[str] = None
    client_id: Optional[str] = None
    client_secret: Optional[str] = None
    app_id: Optional[str] = None
    private_key: Optional[str] = None
    private_key_path: Optional[str] = None
    installation_id: Optional[str] = None
    oauth_token: Optional[str] = None
    oauth_refresh_token: Optional[str] = None

    @classmethod
    def from_token(cls, token: Optional[str] = None) -> "GitHubAuth":
        """Create auth from personal access token"""
        return cls(
            type=AuthType.TOKEN,
            token=token or os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_PAT"),
        )

    @classmethod
    def from_oauth(
        cls,
        client_id: str,
        client_secret: str,
        access_token: Optional[str] = None,
        refresh_token: Optional[str] = None,
    ) -> "GitHubAuth":
        """Create auth from OAuth credentials"""
        return cls(
            type=AuthType.OAUTH,
            client_id=client_id,
            client_secret=client_secret,
            oauth_token=access_token,
            oauth_refresh_token=refresh_token,
        )

    @classmethod
    def from_app(
        cls,
        app_id: str,
        private_key: Optional[str] = None,
        private_key_path: Optional[str] = None,
        installation_id: Optional[str] = None,
    ) -> "GitHubAuth":
        """Create auth from GitHub App"""
        # Load private key from path if provided
        if private_key_path and not private_key:
            private_key = Path(private_key_path).read_text()

        return cls(
            type=AuthType.APP,
            app_id=app_id,
            private_key=private_key,
            private_key_path=private_key_path,
            installation_id=installation_id or os.getenv("GITHUB_APP_INSTALLATION_ID"),
        )

    @classmethod
    def from_github_actions(cls) -> "GitHubAuth":
        """Create auth from GitHub Actions environment"""
        return cls(
            type=AuthType.GITHUB_ACTIONS,
            token=os.getenv("GITHUB_TOKEN"),
        )

    def get_github_token(self) -> Optional[str]:
        """Get token for PyGithub"""
        if self.type == AuthType.TOKEN:
            return self.token
        elif self.type == AuthType.GITHUB_ACTIONS:
            return self.token
        elif self.type == AuthType.OAUTH:
            return self.oauth_token
        elif self.type == AuthType.APP:
            return self._generate_app_token()
        return None

    def _generate_app_token(self) -> Optional[str]:
        """Generate installation token from GitHub App"""
        if not self.private_key or not self.app_id or not self.installation_id:
            return None

        try:
            # Create JWT
            now = int(time.time())
            payload = {
                "iat": now - 60,
                "exp": now + 600,  # 10 minutes
                "iss": self.app_id,
            }
            jwt_token = jwt.encode(payload, self.private_key, algorithm="RS256")

            # In a real implementation, you'd call GitHub API to get installation token
            # For now, return the JWT (PyGithub handles this automatically)
            return jwt_token
        except Exception:
            return None

    def validate_webhook_signature(self, payload: bytes, signature: str) -> bool:
        """Validate GitHub webhook signature"""
        if not self.client_secret:
            return False

        expected = "sha256=" + hmac.new(
            self.client_secret.encode(),
            payload,
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(expected, signature)


def create_auth_from_env() -> GitHubAuth:
    """Create GitHubAuth from environment variables"""
    # Priority: App > OAuth > Token > GitHub Actions
    if os.getenv("GITHUB_APP_ID") and os.getenv("GITHUB_APP_PRIVATE_KEY"):
        return GitHubAuth.from_app(
            app_id=os.getenv("GITHUB_APP_ID", ""),
            private_key=os.getenv("GITHUB_APP_PRIVATE_KEY"),
            private_key_path=os.getenv("GITHUB_APP_PRIVATE_KEY_PATH"),
            installation_id=os.getenv("GITHUB_APP_INSTALLATION_ID"),
        )

    if os.getenv("GITHUB_OAUTH_CLIENT_ID") and os.getenv("GITHUB_OAUTH_CLIENT_SECRET"):
        return GitHubAuth.from_oauth(
            client_id=os.getenv("GITHUB_OAUTH_CLIENT_ID", ""),
            client_secret=os.getenv("GITHUB_OAUTH_CLIENT_SECRET", ""),
            access_token=os.getenv("GITHUB_OAUTH_TOKEN"),
            refresh_token=os.getenv("GITHUB_OAUTH_REFRESH_TOKEN"),
        )

    if os.getenv("GITHUB_TOKEN") or os.getenv("GITHUB_PAT"):
        return GitHubAuth.from_token()

    if os.getenv("GITHUB_ACTIONS") == "true":
        return GitHubAuth.from_github_actions()

    # Default to token (will be None if not set)
    return GitHubAuth.from_token()