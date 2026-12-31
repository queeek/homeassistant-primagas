"""Authentication helper for Primagas OAuth2 flow."""
from __future__ import annotations

import hashlib
import base64
import secrets
import urllib.parse
import logging
import json
import re
from datetime import datetime, timedelta
from typing import Dict, Optional

import aiohttp
from yarl import URL

from .const import (
    LOGIN_URL,
    REDIRECT_URI,
    CLIENT_ID,
    BUSINESS_UNIT,
    SCOPES,
)

_LOGGER = logging.getLogger(__name__)


class PrimagasAuthError(Exception):
    """Authentication was rejected or could not be completed."""


class PrimagasAuth:
    """Handle Primagas OAuth2 authentication."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize the auth handler."""
        self.session = session
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.token_expires_at: Optional[datetime] = None
        self.code_verifier: Optional[str] = None
        self.state: Optional[str] = None

    def _generate_pkce_challenge(self) -> tuple[str, str]:
        """Generate PKCE code verifier and challenge."""
        code_verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode('utf-8').rstrip('=')
        code_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode('utf-8')).digest()
        ).decode('utf-8').rstrip('=')
        return code_verifier, code_challenge

    def get_authorization_url(self) -> str:
        """Get the authorization URL for OAuth2 flow."""
        self.code_verifier, code_challenge = self._generate_pkce_challenge()
        self.state = secrets.token_urlsafe(32)
        
        auth_params = {
            "client_id": CLIENT_ID,
            "scope": " ".join(SCOPES),
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "business_unit": BUSINESS_UNIT,
            "logoutDomain": "https://kunden.primagas.de",
            "ui_locales": "de-DE",
            "enableNewRegistration": "1",
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": self.state,
        }
        
        return f"{LOGIN_URL}?{urllib.parse.urlencode(auth_params)}"

    async def authenticate(self, username: str, password: str) -> None:
        """Sign in through the portal's Azure AD B2C form using PKCE."""
        async with self.session.get(
            self.get_authorization_url(), allow_redirects=False, timeout=30
        ) as response:
            response.raise_for_status()
            page = await response.text()

        match = re.search(r"var SETTINGS\s*=\s*(\{.*?\});", page, re.DOTALL)
        if not match:
            raise PrimagasAuthError("Primagas did not return a supported sign-in page")
        try:
            settings = json.loads(match.group(1))
            csrf = settings["csrf"]
            transaction = settings["transId"]
            tenant = settings["hosts"]["tenant"]
            policy = settings["hosts"]["policy"]
        except (ValueError, KeyError, TypeError) as err:
            raise PrimagasAuthError("Invalid Primagas sign-in page") from err
        if not all(isinstance(value, str) and value for value in (csrf, transaction, policy)):
            raise PrimagasAuthError("Invalid Primagas sign-in page")

        login = URL(LOGIN_URL)
        expected_tenant = login.path.split("/oauth2/")[0]
        if not isinstance(tenant, str) or tenant.lower() != expected_tenant.lower():
            raise PrimagasAuthError("Unexpected Primagas sign-in endpoint")
        base_url = login.origin().with_path(tenant)
        params = {"tx": transaction, "p": policy}
        async with self.session.post(
            f"{base_url}/SelfAsserted",
            params=params,
            headers={"X-CSRF-TOKEN": csrf},
            data={"request_type": "RESPONSE", "signInName": username, "password": password},
            allow_redirects=False,
            timeout=30,
        ) as response:
            if response.status in (400, 401, 403):
                raise PrimagasAuthError(
                    f"Primagas rejected the sign-in request (HTTP {response.status})"
                )
            response.raise_for_status()
            try:
                result = await response.json(content_type=None)
            except ValueError as err:
                raise PrimagasAuthError("Invalid Primagas sign-in response") from err
            if not isinstance(result, dict) or str(result.get("status")) != "200":
                raise PrimagasAuthError("Primagas rejected the credentials or requires additional verification")

        url = URL(f"{base_url}/api/CombinedSigninAndSignup/confirmed").with_query(
            {**params, "csrf_token": csrf, "rememberMe": "false"}
        )
        for _ in range(10):
            async with self.session.get(
                url, allow_redirects=False, timeout=30
            ) as response:
                response.raise_for_status()
                location = response.headers.get("Location")
                if response.status not in (301, 302, 303, 307, 308) or not location:
                    raise PrimagasAuthError("Primagas sign-in did not return an authorization code")
                url = url.join(URL(location))
            callback = URL(REDIRECT_URI)
            if url.origin() == callback.origin() and url.path == callback.path:
                if url.query.get("state") != self.state:
                    raise PrimagasAuthError("Invalid OAuth state returned by Primagas")
                code = url.query.get("code")
                if not code or url.query.get("error"):
                    raise PrimagasAuthError("Primagas authorization was rejected")
                await self.exchange_code_for_tokens(code)
                return
            if url.origin() != login.origin():
                raise PrimagasAuthError("Unexpected Primagas sign-in redirect")
        raise PrimagasAuthError("Too many Primagas sign-in redirects")

    async def _request_tokens(self, data: dict[str, str]) -> None:
        """Request and validate tokens without logging credentials or tokens."""
        token_url = LOGIN_URL.replace("/authorize", "/token")
        async with self.session.post(
            token_url, data=data, allow_redirects=False, timeout=30
        ) as response:
            if 300 <= response.status < 400:
                raise PrimagasAuthError("Unexpected Primagas token redirect")
            if response.status in (400, 401, 403):
                raise PrimagasAuthError("Primagas rejected the token request")
            response.raise_for_status()
            try:
                tokens = await response.json()
                access_token = tokens["access_token"]
                expires_in = int(tokens["expires_in"])
                refresh_token = tokens.get("refresh_token", self.refresh_token)
            except (ValueError, KeyError, TypeError) as err:
                raise PrimagasAuthError("Invalid Primagas token response") from err
            if (
                not isinstance(access_token, str) or not access_token
                or expires_in <= 0
                or (refresh_token is not None and not isinstance(refresh_token, str))
            ):
                raise PrimagasAuthError("Invalid Primagas token response")
            self.access_token = access_token
            self.refresh_token = refresh_token
            self.token_expires_at = datetime.now() + timedelta(seconds=expires_in)

    async def exchange_code_for_tokens(self, authorization_code: str) -> bool:
        """Exchange authorization code for access and refresh tokens."""
        if not self.code_verifier:
            raise PrimagasAuthError("No PKCE code verifier available")

        token_data = {
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "code": authorization_code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": self.code_verifier,
        }

        await self._request_tokens(token_data)
        return True

    async def refresh_access_token(self) -> bool:
        """Refresh the access token using the refresh token."""
        if not self.refresh_token:
            raise PrimagasAuthError("No refresh token available")

        refresh_data = {
            "grant_type": "refresh_token",
            "client_id": CLIENT_ID,
            "refresh_token": self.refresh_token,
        }

        await self._request_tokens(refresh_data)
        return True

    def is_token_valid(self) -> bool:
        """Check if the current access token is valid."""
        if not self.access_token:
            return False
        
        if not self.token_expires_at:
            return True  # Assume valid if no expiration time
        
        # Add 5 minute buffer before expiration
        return datetime.now() < (self.token_expires_at - timedelta(minutes=5))

    async def ensure_valid_token(self) -> bool:
        """Ensure we have a valid access token."""
        if self.is_token_valid():
            return True
        
        if self.refresh_token:
            return await self.refresh_access_token()
        
        _LOGGER.warning("No valid token and no refresh token available")
        return False

    def get_auth_headers(self) -> Dict[str, str]:
        """Get authorization headers for API requests."""
        if not self.access_token:
            return {}
        
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def set_tokens(self, access_token: str, refresh_token: str | None = None, expires_in: int = 3600) -> None:
        """Manually set tokens (for testing or manual token extraction)."""
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.token_expires_at = datetime.now() + timedelta(seconds=expires_in)
        _LOGGER.info("Tokens set manually")