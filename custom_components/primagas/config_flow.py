"""Config flow for Primagas integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_USERNAME, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError

from .api import PrimagasAPI, PrimagasAuthError, PrimagasAPIError
from .const import DOMAIN, CONF_ACCOUNT_ID, CONF_DELIVERY_POINT_ID, CONF_ASSET_ID

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Required(CONF_ACCOUNT_ID): str,
        vol.Required(CONF_DELIVERY_POINT_ID): str,
        vol.Required(CONF_ASSET_ID): str,
    }
)


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """
    api = PrimagasAPI(
        username=data[CONF_USERNAME],
        password=data[CONF_PASSWORD],
        account_id=data[CONF_ACCOUNT_ID],
        delivery_point_id=data[CONF_DELIVERY_POINT_ID],
        asset_id=data[CONF_ASSET_ID],
    )

    try:
        # Test the connection
        if not await api.test_connection():
            raise InvalidAuth
    except PrimagasAuthError as err:
        raise InvalidAuth from err
    except PrimagasAPIError as err:
        raise CannotConnect from err
    finally:
        await api.close()

    # Return info that you want to store in the config entry.
    return {
        "title": f"Primagas Tank {data[CONF_ASSET_ID]}",
        "data": data,
    }


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Primagas."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        
        if user_input is not None:
            try:
                info = await validate_input(self.hass, user_input)
            except CannotConnect as err:
                _LOGGER.warning("Could not connect to Primagas during setup: %s", err.__cause__)
                errors["base"] = "cannot_connect"
            except InvalidAuth as err:
                _LOGGER.warning("Primagas authentication failed during setup: %s", err.__cause__)
                errors["base"] = "invalid_auth"
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                # Create a unique ID for this config entry
                unique_id = f"{user_input[CONF_ACCOUNT_ID]}_{user_input[CONF_ASSET_ID]}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                
                return self.async_create_entry(title=info["title"], data=info["data"])

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
            description_placeholders={
                "login_url": "https://login.primagas.de/...",
                "api_url": "https://api.shvenergy.com/assets-api/v1/...",
            },
        )


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""