"""Constants for the Primagas integration."""

DOMAIN = "primagas"

# Configuration keys
CONF_ACCOUNT_ID = "account_id"
CONF_DELIVERY_POINT_ID = "delivery_point_id"
CONF_ASSET_ID = "asset_id"

# API URLs
LOGIN_URL = "https://login.primagas.de/depgprodaadb2c.onmicrosoft.com/b2c_1a_signinorsignup/oauth2/v2.0/authorize"
API_BASE_URL = "https://api.shvenergy.com/assets-api/v1"
PORTAL_URL = "https://kunden.primagas.de"
REDIRECT_URI = "https://kunden.primagas.de/api/auth/callback/azureadb2c"

# OAuth2 parameters
CLIENT_ID = "15f4b687-8555-413c-bafd-acb38cff6837"
BUSINESS_UNIT = "DE-PG"
SCOPES = [
    "offline_access",
    "openid",
    "profile",
    "https://depgprodaadb2c.onmicrosoft.com/customer-portal/customer-portal-api",
    "https://depgprodaadb2c.onmicrosoft.com/customer-portal/customer-portal-identity-api",
    "https://depgprodaadb2c.onmicrosoft.com/customer-portal/customer-portal-sitecore"
]

# Sensor types
SENSOR_TYPES = {
    "tank_level": {
        "name": "Tank Level",
        "unit": "%",
        "icon": "mdi:propane-tank",
        "device_class": None,
        "state_class": "measurement",
    },
    "tank_volume": {
        "name": "Tank Volume",
        "unit": "L",
        "icon": "mdi:propane-tank",
        "device_class": None,
        "state_class": "measurement",
    },
    "last_reading": {
        "name": "Last Reading",
        "unit": None,
        "icon": "mdi:clock-outline",
        "device_class": "timestamp",
        "state_class": None,
    },
}

# Default values
DEFAULT_SCAN_INTERVAL = 30  # minutes