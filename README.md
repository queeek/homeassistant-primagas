# Primagas Home Assistant Integration

This custom integration allows you to monitor your Primagas gas tank levels directly in Home Assistant.

## Features

- Monitor gas tank level percentage
- Track tank volume in liters
- View last reading timestamp
- Automatic updates every three hours, configurable down to 15 minutes
- Tank capacity, remaining-days and delivery/runout forecasts, and inspection dates
- German and English language support

## Installation

### HACS Marketplace (Recommended)

The GitHub repository must be publicly accessible. Private repositories cannot be
installed through HACS, including its marketplace interface.

1. Open HACS from the Home Assistant sidebar.
2. If Primagas is not listed, open the three-dot menu and select **Custom repositories**.
3. Add `https://github.com/queeek/homeassistant-primagas` with type **Integration**.
4. Search the HACS repository table for **Primagas** and open its details.
5. Select **Download**, choose the latest version of the default branch (`main`),
   and confirm the download.
6. Restart Home Assistant.
7. Go to **Settings > Devices & services > Add integration** and select **Primagas**.

HACS downloads `custom_components/primagas` directly from the repository; a
`primagas.zip` release asset is not required. Adding this repository to HACS does
not automatically include it in the default marketplace catalog.

#### Updating an existing HACS installation

After the changes have been pushed to GitHub, find Primagas in HACS and select
**Update information** from its three-dot menu. Then select **Redownload** and
choose `main` (not the old `f9d8b5b` revision). Restart Home Assistant afterward.

If HACS reports that `hacs.json` is missing, verify that
https://raw.githubusercontent.com/queeek/homeassistant-primagas/main/hacs.json
is accessible without signing in to GitHub. A 404 can mean that the repository is
private or that the selected revision has not been published; it does not
necessarily mean the local file is missing.

### Manual Installation

1. Copy the `custom_components/primagas` folder to your Home Assistant `custom_components` directory
2. Restart Home Assistant
3. Go to Configuration → Integrations
4. Click "Add Integration" and search for "Primagas"

## Configuration

1. Go to Configuration → Integrations in Home Assistant
2. Click "Add Integration" and search for "Primagas"
3. Enter your configuration details:

### Required Information

- **Username**: Your Primagas login username
- **Password**: Your Primagas login password
- **Delivery Point ID (optional)**: Read from the selected account when left blank
- **Asset ID (optional)**: Read from the selected delivery point when left blank

The Account ID is read automatically after sign-in. A single linked account is
selected automatically; if several accounts are linked, setup shows an account
selection step. No linked accounts produces an explicit setup error.

Delivery points are read from the account's `deliveryAddressId` values; tank IDs
are read from the delivery point's assets. Single results are selected
automatically. Multiple delivery points or tanks produce a selection step.
Meters and other non-tank assets are excluded. Missing delivery points or tanks
produce an explicit setup error rather than guessed identifiers.

Manual IDs override discovery independently. All resolved IDs are saved in the
integration configuration.

## Sensors

The integration creates the following sensors:

- **Tank Level**: Current tank level as a percentage (0-100%)
- **Tank Volume**: Current filling volume in liters, reported by the assets API
- **Last Reading**: Timestamp of the last meter reading
- **Tank Capacity**: Total tank capacity in liters
- **Estimated Remaining Days**: The portal's stock forecast
- **Predicted Order / Delivery / Runout**: The portal's forecast dates
- **Last Internal / External Inspection**: The tank's inspection dates
- **Container Number (Behälternummer)**: The selected Asset ID (diagnostic)
- **Installation Number (Anlagennummer)**: The portal's `assetNumber` (diagnostic),
  not a serial number

Installation number, status, telemetry availability, installation type, color, maximum
filling level/volume, and replenishment information are available as sensor
attributes. Forecasts are estimates from Primagas, not new meter measurements.
Missing optional values are marked unavailable rather than invented.

The initial readings are fetched immediately when the integration is set up or
reloaded. A recent API fetch does not imply a recent tank measurement; **Last
Reading** shows the timestamp provided by Primagas.

### Polling options

The default polling interval is **180 minutes (three hours)**. Under
**Settings > Devices & services > Primagas > Configure**, set **Polling interval
(minutes)** to **15** for updates every fifteen minutes. Saving the options reloads
the integration and immediately fetches current data.

If credentials change or access is rejected, Home Assistant offers a
reauthentication flow for the existing tank.

## API Information

This integration uses the Primagas API endpoints:

- **Login**: `https://login.primagas.de/...` (OAuth2 authentication)
- **Tank Data**: `https://api.shvenergy.com/assets-api/v1/business-units/DE-PG/accounts/{account_id}/delivery-points/{delivery_point_id}/assets/{asset_id}/readings`
- **Tank Metadata**: `https://api.shvenergy.com/assets-api/v1/business-units/DE-PG/accounts/{account_id}/delivery-points/{delivery_point_id}/assets`
- **Linked Accounts**: The portal's authenticated `user-info` API, using `user.group-scopes[].scope.account`
- **Delivery Points**: `https://api.shvenergy.com/customer-portals-api/v1/business-units/DE-PG/accounts/{account_id}/delivery-points`

## Authentication Note

The integration signs in with your Primagas username and password using the portal's
OAuth2 authorization-code flow with PKCE. Tokens are obtained automatically, renewed
when necessary, and kept in memory. No manual token extraction is required.
The API gateway subscription key is read from the portal's current application
configuration at runtime; it is not stored in this repository or entered manually.

Your account must support the portal's email/password sign-in. Interactive steps
such as password resets or additional verification must be completed in the
customer portal before retrying setup in Home Assistant.

## Troubleshooting

### Common Issues

1. **Authentication Failed**
   - Verify your username and password are correct
   - Check that your account has access to the customer portal

2. **Cannot Connect**
   - Verify your internet connection and access to `login.primagas.de`
   - Check that the Primagas API is accessible
   - Ensure your Account ID, Delivery Point ID, and Asset ID are correct

3. **No Data**
   - Verify your tank has recent readings
   - Check the logs for API response details

### Logging

To enable debug logging, add this to your `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.primagas: debug
```

## Support

If you encounter issues:

1. Check the Home Assistant logs for error messages
2. Verify your configuration parameters
3. Ensure your Primagas account is active and accessible

## Development

This integration is built using:

- Home Assistant's integration framework
- OAuth2 authorization-code authentication with PKCE and automatic token renewal
- Async HTTP requests with aiohttp
- Data update coordinator for efficient polling

## License

This project is licensed under the MIT License.
The Primagas branding images in `custom_components/primagas/brand` are original
Primagas assets, not covered by this project's MIT license:
[logo](https://cdn.primagas.de/shvenergy-06p7sbdm/media/sites/germany/logo/primagas_de_logo.svg)
and [icon](https://cdn.primagas.de/shvenergy-06p7sbdm/media/sites/germany/logo/primagas_de_icon_192.png).
All rights to these assets remain with their respective owners.

## Disclaimer

This is an unofficial integration and is not affiliated with or endorsed by Primagas. Use at your own risk.
