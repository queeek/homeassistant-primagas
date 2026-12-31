"""Config flow for Primagas integration."""
from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_USERNAME, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.exceptions import HomeAssistantError

from .api import PrimagasAPI, PrimagasAuthError, PrimagasAPIError
from .const import (
    DOMAIN, CONF_ACCOUNT_ID, CONF_DELIVERY_POINT_ID, CONF_ASSET_ID,
    CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

SELECTION_KEYS = {
    "account": CONF_ACCOUNT_ID,
    "delivery_point": CONF_DELIVERY_POINT_ID,
    "asset": CONF_ASSET_ID,
}

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Optional(CONF_DELIVERY_POINT_ID): str,
        vol.Optional(CONF_ASSET_ID): str,
    }
)


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """
    data = dict(data)
    api = PrimagasAPI(
        username=data[CONF_USERNAME],
        password=data[CONF_PASSWORD],
        account_id=(data.get(CONF_ACCOUNT_ID) or "").strip(),
        delivery_point_id="",
        asset_id="",
        session=async_get_clientsession(hass),
        auth_session=async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar(quote_cookie=False)),
    )

    try:
        if not api.account_id:
            accounts = await api.get_account_ids()
            if not accounts:
                raise NoAccounts
            if len(accounts) > 1:
                return {"step": "account", "choices": accounts, "data": data}
            api.account_id = accounts[0]
        data[CONF_ACCOUNT_ID] = api.account_id
        api.delivery_point_id = (data.get(CONF_DELIVERY_POINT_ID) or "").strip()
        if not api.delivery_point_id:
            delivery_points = await api.get_delivery_point_ids()
            if not delivery_points:
                raise NoDeliveryPoints
            if len(delivery_points) > 1:
                return {"step": "delivery_point", "choices": delivery_points, "data": data}
            api.delivery_point_id = delivery_points[0]
        data[CONF_DELIVERY_POINT_ID] = api.delivery_point_id
        api.asset_id = (data.get(CONF_ASSET_ID) or "").strip()
        if not api.asset_id:
            assets = await api.get_asset_ids()
            if not assets:
                raise NoAssets
            if len(assets) > 1:
                return {"step": "asset", "choices": assets, "data": data}
            api.asset_id = assets[0]
        data[CONF_ASSET_ID] = api.asset_id
        readings = await api.get_tank_readings()
    except PrimagasAuthError as err:
        raise InvalidAuth from err
    except PrimagasAPIError as err:
        raise CannotConnect from err
    finally:
        await api.close()

    # Return info that you want to store in the config entry.
    return {
        "title": f"Primagas Tank {readings['asset_info'].get('asset_number') or data[CONF_ASSET_ID]}",
        "data": data,
    }

async def _validate_step(
    hass: HomeAssistant, data: dict[str, Any], errors: dict[str, str]
) -> dict[str, Any] | None:
    """Validate setup and reauthentication with the same user-facing errors."""
    try:
        return await validate_input(hass, data)
    except CannotConnect as err:
        _LOGGER.warning("Could not connect to Primagas during setup: %s", err.__cause__)
        errors["base"] = "cannot_connect"
    except InvalidAuth as err:
        _LOGGER.warning("Primagas authentication failed during setup: %s", err.__cause__)
        errors["base"] = "invalid_auth"
    except NoAccounts:
        _LOGGER.warning("Primagas returned no linked accounts for this login")
        errors["base"] = "no_accounts"
    except NoDeliveryPoints:
        _LOGGER.warning("Primagas returned no delivery points for the selected account")
        errors["base"] = "no_delivery_points"
    except NoAssets:
        _LOGGER.warning("Primagas returned no tank assets for the selected delivery point")
        errors["base"] = "no_assets"
    except Exception:
        _LOGGER.exception("Unexpected exception during Primagas setup")
        errors["base"] = "unknown"
    return None


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Primagas."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the configuration-selection state."""
        super().__init__()
        self._choices: dict[str, list[str]] = {}
        self._user_data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> PrimagasOptionsFlow:
        """Return polling options."""
        return PrimagasOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        
        if user_input is not None:
            if info := await _validate_step(self.hass, user_input, errors):
                return await self._async_finish_validation(info)

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Choose among the accounts discovered for this login."""
        return await self._async_step_selection("account", user_input)

    async def async_step_delivery_point(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Choose a delivery point belonging to the selected account."""
        return await self._async_step_selection("delivery_point", user_input)

    async def async_step_asset(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Choose a tank belonging to the selected delivery point."""
        return await self._async_step_selection("asset", user_input)

    async def _async_finish_validation(
        self, info: dict[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Continue discovery or save the fully resolved tank."""
        if "step" in info:
            step = info["step"]
            self._choices[step] = info["choices"]
            self._user_data = info["data"]
            return await self._async_step_selection(step)
        return await self._async_create_tank_entry(info)

    async def _async_step_selection(
        self, step: str, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Validate a selection and continue with the remaining IDs."""
        choices = self._choices.get(step)
        if not choices:
            return await self.async_step_user()
        key = SELECTION_KEYS[step]
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(key) not in choices:
                errors[key] = f"invalid_{step}"
            else:
                data = {**self._user_data, key: user_input[key]}
                if info := await _validate_step(self.hass, data, errors):
                    return await self._async_finish_validation(info)
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema({
                vol.Required(key): vol.In(choices),
            }),
            errors=errors,
        )

    async def _async_create_tank_entry(
        self, info: dict[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Save the selected account and validated tank without duplicates."""
        await self.async_set_unique_id(
            f"{info['data'][CONF_ACCOUNT_ID]}_{info['data'][CONF_ASSET_ID]}"
        )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=info["title"], data=info["data"])

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> config_entries.ConfigFlowResult:
        """Start reauthentication without creating another tank."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Replace expired or changed credentials for the existing entry."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            if info := await _validate_step(self.hass, data, errors):
                return self.async_update_reload_and_abort(
                    entry, data_updates=info["data"], reason="reauth_successful"
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({
                vol.Required(CONF_USERNAME, default=entry.data[CONF_USERNAME]): str,
                vol.Required(CONF_PASSWORD): str,
            }),
            errors=errors,
        )


class PrimagasOptionsFlow(config_entries.OptionsFlow):
    """Configure polling independently of credentials."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Set the polling interval in minutes."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(int, vol.Range(min=1)),
            }),
        )


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""


class NoAccounts(HomeAssistantError):
    """Error to indicate the login has no linked accounts."""


class NoDeliveryPoints(HomeAssistantError):
    """Error to indicate the account has no delivery points."""


class NoAssets(HomeAssistantError):
    """Error to indicate the delivery point has no tank assets."""