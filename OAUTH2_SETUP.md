# Primagas Authentication Setup

The integration automatically obtains OAuth2 tokens through the Primagas customer
portal's Azure AD B2C email/password sign-in. It uses PKCE, validates the OAuth
state, and renews tokens before they expire. If a refresh token is rejected, it
signs in again with the configured credentials.

Tank API requests also require the portal's API gateway subscription key and
`cp-client: web` and `assetType: Tank`. The integration reads the published key from the customer
portal's current application bundle and keeps it in memory. No key is embedded
in the integration or needs to be entered during setup. If the portal changes
its configuration format, the integration reports an API connection error
instead of treating it as an incorrect password.

## Setup

1. Confirm you can sign in at https://kunden.primagas.de with your email and password.
2. Complete any password reset or additional verification requested by the portal.
3. Add the Primagas integration in Home Assistant.
4. Enter your username and password. The Account ID is read automatically from
   the portal's authenticated user info. If several accounts are linked to your
   login, select one in the next step.
5. Leave Delivery Point ID and Asset ID blank to read the actual delivery points
   and tank assets from the selected account. Single results are selected
   automatically; multiple results are presented for selection. You may override
   either ID manually in the initial form.

No browser token extraction, manual token configuration, or OAuth callback URL
registration is needed. Tokens stay in memory; the integration signs in again
after a Home Assistant restart.

## Troubleshooting

- **Invalid authentication**: Check the credentials and complete any interactive
  steps in the customer portal before retrying.
- **Sign-in request rejected (HTTP 400)**: Update to integration version 1.0.2 or
  newer and restart Home Assistant. Earlier versions quoted authentication cookies,
  which Azure AD B2C rejects before it checks your credentials.
- **Cannot connect**: Check that Home Assistant can reach `login.primagas.de`,
  `kunden.primagas.de`, `func-euw-nl-hq-p-custidentityapi.azurewebsites.net`, and
  `api.shvenergy.com`. Also verify your tank IDs.
- **No linked accounts**: Check that the same login has access to a customer
  account in the Primagas portal.
- **No delivery points or tanks**: Check the selected account and delivery point
  in the portal. Only tank assets can be monitored by this integration.
- **Renewed access token rejected**: Update to version 1.0.3 or newer and restart
  Home Assistant. Earlier versions omitted the required API gateway headers.

For more detail, enable integration logging:

```yaml
logger:
  logs:
    custom_components.primagas: debug
```

Never share your password, access tokens, refresh tokens, or full browser login
responses. Configuration contains your credentials and must be treated as sensitive.
