# OAuth2 Token Extraction Guide for Primagas Integration

Since the Primagas API uses OAuth2 authentication with a complex flow, you'll need to manually extract authentication tokens from your browser session. This guide walks you through the process.

## Prerequisites

- A valid Primagas customer account
- Access to your browser's developer tools
- Your account details (Account ID, Delivery Point ID, Asset ID)

## Step 1: Find Your Account Information

1. Log in to your Primagas customer portal at https://kunden.primagas.de
2. Navigate to your account overview
3. Note down your **Account ID** (usually a 6-digit number like `821465`)
4. Your **Delivery Point ID** is typically your Account ID + `_T_1` (e.g., `821465_T_1`)
5. Your **Asset ID** is typically the same as your Delivery Point ID (e.g., `821465_T_1`)

## Step 2: Extract OAuth2 Tokens

### Method 1: Using Browser Developer Tools

1. **Open Developer Tools**
   - Chrome/Edge: Press `F12` or `Ctrl+Shift+I`
   - Firefox: Press `F12` or `Ctrl+Shift+I`
   - Safari: Press `Cmd+Option+I`

2. **Go to Network Tab**
   - Click on the "Network" tab in developer tools
   - Make sure "Preserve log" is enabled

3. **Log in to Primagas**
   - Navigate to https://kunden.primagas.de
   - Log in with your credentials
   - Wait for the page to fully load

4. **Find API Requests**
   - In the Network tab, look for requests to `api.shvenergy.com`
   - Look for requests with `Authorization: Bearer` headers
   - Click on one of these requests

5. **Extract the Token**
   - In the request headers, find the `Authorization` header
   - Copy the token after `Bearer ` (everything after "Bearer ")
   - This is your access token

### Method 2: Using Browser Console

1. **Open Browser Console**
   - Press `F12` and go to the "Console" tab

2. **Run Token Extraction Script**
   ```javascript
   // Run this in the browser console after logging in
   fetch('/api/auth/session')
     .then(response => response.json())
     .then(data => {
       console.log('Session data:', data);
       if (data.accessToken) {
         console.log('Access Token:', data.accessToken);
       }
     })
     .catch(error => console.error('Error:', error));
   ```

## Step 3: Configure Home Assistant Integration

1. **Install the Integration**
   - Copy the `custom_components/primagas` folder to your Home Assistant `custom_components` directory
   - Restart Home Assistant

2. **Add Integration**
   - Go to Configuration → Integrations
   - Click "Add Integration"
   - Search for "Primagas"

3. **Enter Configuration**
   - Username: Your Primagas username
   - Password: Your Primagas password
   - Account ID: Your account ID (e.g., `821465`)
   - Delivery Point ID: Your delivery point ID (e.g., `821465_T_1`)
   - Asset ID: Your asset ID (e.g., `821465_T_1`)

4. **Manual Token Setup (if needed)**
   - If automatic authentication fails, you can manually set tokens
   - Edit the integration configuration
   - Add the extracted access token

## Step 4: Verify API Endpoints

You can test the API endpoints manually to ensure they work:

### Test URL Structure
```
https://api.shvenergy.com/assets-api/v1/business-units/DE-PG/accounts/{ACCOUNT_ID}/delivery-points/{DELIVERY_POINT_ID}/assets/{ASSET_ID}/readings
```

### Example for Account ID 821465:
```
https://api.shvenergy.com/assets-api/v1/business-units/DE-PG/accounts/821465/delivery-points/821465_T_1/assets/821465_T_1/readings
```

### Test with curl:
```bash
curl -H "Authorization: Bearer YOUR_ACCESS_TOKEN" \
     "https://api.shvenergy.com/assets-api/v1/business-units/DE-PG/accounts/821465/delivery-points/821465_T_1/assets/821465_T_1/readings"
```

## Troubleshooting

### Common Issues

1. **Invalid Account ID**
   - Double-check your account ID in the Primagas portal
   - Ensure it's exactly as shown (usually 6 digits)

2. **Wrong Delivery Point/Asset ID Format**
   - Most installations use `{ACCOUNT_ID}_T_1` format
   - Some may use different suffixes like `_T_2` for multiple tanks

3. **Token Expired**
   - Access tokens typically expire after 1 hour
   - You may need to extract a new token periodically
   - The integration should handle token refresh automatically

4. **API Access Denied**
   - Ensure your account has API access enabled
   - Contact Primagas support if you get 403 errors

### Getting Help

1. **Check Home Assistant Logs**
   ```yaml
   # Add to configuration.yaml
   logger:
     logs:
       custom_components.primagas: debug
   ```

2. **Test with the Provided Script**
   - Run `python3 test_integration.py` to test the API connection
   - Update the script with your credentials first

3. **API Response Examples**
   - The API should return JSON with tank readings
   - Look for fields like `level_percentage`, `volume_liters`, `timestamp`

## Security Notes

- **Never share your access tokens publicly**
- **Tokens should be treated as passwords**
- **Consider using Home Assistant's secrets.yaml for sensitive data**
- **Tokens may expire and need periodic renewal**

## Advanced Configuration

### Using secrets.yaml
```yaml
# secrets.yaml
primagas_username: "your_username"
primagas_password: "your_password"
primagas_account_id: "821465"
```

### Custom Update Intervals
The integration updates every 30 minutes by default. You can modify this in the code if needed.

## Support

If you encounter issues:
1. Check the Home Assistant logs for detailed error messages
2. Verify your account credentials and IDs
3. Test the API endpoints manually with curl
4. Ensure your Primagas account has API access