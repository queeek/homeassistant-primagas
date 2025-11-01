"""Authentication helper for Primagas OAuth2 flow."""
from __future__ import annotations

import asyncio
import hashlib
import base64
import secrets
import urllib.parse
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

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


class PrimagasAuth:
    """Handle Primagas OAuth2 authentication."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize the auth handler."""
        self.session = session
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.token_expires_at: Optional[datetime] = None
        self.code_verifier: Optional[str] = None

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
        }
        
        return f"{LOGIN_URL}?{urllib.parse.urlencode(auth_params)}"

    async def exchange_code_for_tokens(self, authorization_code: str) -> bool:
        """Exchange authorization code for access and refresh tokens."""
        if not self.code_verifier:
            _LOGGER.error("No code verifier available")
            return False

        token_url = LOGIN_URL.replace("/authorize", "/token")
        
        token_data = {
            "grant_type": "authorization_code",
            "client_id": CLIENT_ID,
            "code": authorization_code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": self.code_verifier,
        }

        try:
            async with self.session.post(
                token_url,
                data=token_data,
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            ) as response:
                if response.status == 200:
                    token_response = await response.json()
                    
                    self.access_token = token_response.get("access_token")
                    self.refresh_token = token_response.get("refresh_token")
                    
                    # Calculate token expiration
                    expires_in = token_response.get("expires_in", 3600)
                    self.token_expires_at = datetime.now() + timedelta(seconds=expires_in)
                    
                    _LOGGER.info("Successfully obtained access token")
                    return True
                else:
                    error_text = await response.text()
                    _LOGGER.error("Token exchange failed: %s - %s", response.status, error_text)
                    return False

        except Exception as err:
            _LOGGER.error("Error during token exchange: %s", err)
            return False

    async def refresh_access_token(self) -> bool:
        """Refresh the access token using the refresh token."""
        if not self.refresh_token:
            _LOGGER.error("No refresh token available")
            return False

        token_url = LOGIN_URL.replace("/authorize", "/token")
        
        refresh_data = {
            "grant_type": "refresh_token",
            "client_id": CLIENT_ID,
            "refresh_token": self.refresh_token,
        }

        try:
            async with self.session.post(
                token_url,
                data=refresh_data,
                headers={"Content-Type": "application/x-www-form-urlencoded"}
            ) as response:
                if response.status == 200:
                    token_response = await response.json()
                    
                    self.access_token = token_response.get("access_token")
                    # Update refresh token if provided
                    if "refresh_token" in token_response:
                        self.refresh_token = token_response["refresh_token"]
                    
                    # Calculate token expiration
                    expires_in = token_response.get("expires_in", 3600)
                    self.token_expires_at = datetime.now() + timedelta(seconds=expires_in)
                    
                    _LOGGER.info("Successfully refreshed access token")
                    return True
                else:
                    error_text = await response.text()
                    _LOGGER.error("Token refresh failed: %s - %s", response.status, error_text)
                    return False

        except Exception as err:
            _LOGGER.error("Error during token refresh: %s", err)
            return False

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

    def set_tokens(self, access_token: str, refresh_token: str = None, expires_in: int = 3600) -> None:
        """Manually set tokens (for testing or manual token extraction)."""
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.token_expires_at = datetime.now() + timedelta(seconds=expires_in)
        _LOGGER.info("Tokens set manually")