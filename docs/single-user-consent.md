# Delegated consent for one Microsoft 365 user

Use this setup when CKM365 should act as one named user in a tenant,
including a tenant where that user has no Entra admin role. An Entra
administrator can approve delegated Microsoft Graph scopes on behalf of
that user alone. Exchange still enforces that user's mailbox permissions
on every request. [Microsoft's single-user procedure][single-user]

## Register the client

1. In the user's home tenant, create a dedicated single-tenant application
   for CKM365. A regular member can create it if the tenant allows user app
   registration. Record the Directory (tenant) ID and Application (client)
   ID from **Overview** for the CKM365 profile.
2. Under **Authentication**, enable **Allow public client flows**.
   Device-code sign-in works with an empty redirect URI list and uses no
   client secret. [Microsoft's public-client setup][public-client]
3. Under **API permissions**, declare the intended **Microsoft Graph →
   Delegated permissions** so the administrator can review them. Use a
   dedicated registration so the grant applies to CKM365's client ID.

App registration and consent are separate. Entra evaluates the scopes
the client requests during sign-in, including scopes requested
dynamically. The **Admin consent required** column is the permission's
default, and tenant policy can still block self-consent. Microsoft's
managed default excludes common mail and calendar scopes, including
`Mail.Read` and `Calendars.Read`. [Dynamic consent][dynamic-consent] ·
[Tenant consent policies][consent-policy]

## Match the grant to the client

Check the scopes used by the installed version for both **device-code
login** and **runtime token acquisition**. The stock CKM365 2.16.0 profile
uses these Microsoft Graph scopes.

| Operation | Scopes |
|---|---|
| Login and write tier | `Mail.ReadWrite`, `Mail.ReadWrite.Shared`, `Calendars.ReadWrite`, `Calendars.ReadWrite.Shared` |
| Read-only server | `Mail.Read`, `Mail.Read.Shared`, `Calendars.Read`, `Calendars.Read.Shared` |
| Send opt-in | Write-tier scopes plus `Mail.Send` and `Mail.Send.Shared` |

A client that supports a narrower request can use `Mail.ReadWrite`,
`Mail.Send`, and `Calendars.Read` to read, draft, and send mail from the
signed-in mailbox and read its calendar. That narrower grant does not
cover the stock login above. CKM365's MSAL device flow also requests
`openid`, `profile`, and `offline_access` for sign-in and token refresh.
Entra can include previously granted scopes in a token response. For
example, a request for `Calendars.Read` can return a token that also lists
`Calendars.ReadWrite`. Check the actual grant when reviewing the
permissions the app can use.

## Give and verify the single-user grant

Have the tenant administrator follow [Microsoft's PowerShell or Graph
procedure][single-user]. Resolve these three **object IDs** in the same
tenant.

| Object | How to find it |
|---|---|
| CKM365 client service principal | Find the CKM365 enterprise app by its Application (client) ID, then copy its enterprise app Object ID |
| Microsoft Graph service principal | Find the Microsoft Graph enterprise app and copy its Object ID |
| User | Look up the named user's work account in Entra and copy its Object ID |

Create an `oauth2PermissionGrant` with the CKM365 service principal object
ID as `clientId`, the Graph service principal object ID as `resourceId`,
`consentType = Principal`, the user object ID as `principalId`, and the
approved scopes as a space-delimited string. If a matching grant already
exists, review and update that grant. Check **Users and groups** for the
user's assignment if the enterprise app requires assignment.

Use the documented Graph or PowerShell procedure to update a specific
grant. The Azure CLI `az ad app permission grant` implementation can
delete existing grants for the same client and resource before it
creates a grant, including grants for other users.
[Azure CLI implementation][azure-cli-grant]

In **Enterprise apps → CKM365 → Permissions**, check **User consent** for
the user's grant and its scopes. The Graph grant is authoritative if the
portal view is unclear. The **Admin consent** tab and **Grant admin
consent** button are for organization-wide grants. An empty **Admin
consent** tab is compatible with an active single-user grant.
[Microsoft's grant review guide][review-grants]

## Sign in and troubleshoot

Use the `device_code` profile and sign in as the user named in the
grant. Once the login succeeds, run `uv run ckm365 doctor` to verify the
saved account and cache, then use a read-only smoke check for live access.
[CKM365 profile and login instructions](onboarding.md#the-five-steps)

- **Need admin approval after IT made a change.** Confirm the app ID,
  user object ID, and exact scopes on the grant. A device-code test for
  narrower scopes can succeed while the regular login still requests
  additional scopes. [Microsoft's consent troubleshooting][consent-errors]
- **The browser is blocked and the terminal keeps waiting.** Stop the
  poll with Ctrl+C. Share the browser error and attempt timestamp with
  IT, plus the correlation ID if available. In **Entra ID → Monitoring &
  health → Sign-in logs**, IT can filter by user and app to get the failure
  reason and Conditional Access result. The token poll may never receive
  the browser's reason. [Device-code polling][device-code] ·
  [Microsoft's sign-in troubleshooting][sign-in-logs]
- **A shared mailbox returns 403.** The grant authorizes the app's
  delegated Graph scopes. Exchange separately controls whether the user
  can open a shared mailbox and send from it. Confirm mailbox access and,
  for sending, the appropriate **Send As** or **Send on Behalf** rights.
  [Microsoft's shared-sender guide][shared-send]

[single-user]: https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/grant-consent-single-user
[public-client]: https://learn.microsoft.com/en-us/entra/identity-platform/scenario-desktop-app-configuration
[dynamic-consent]: https://learn.microsoft.com/en-us/entra/identity-platform/consent-types-developer#incremental-and-dynamic-user-consent
[consent-policy]: https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/manage-app-consent-policies
[review-grants]: https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/manage-application-permissions
[consent-errors]: https://learn.microsoft.com/en-us/troubleshoot/entra/entra-id/app-integration/troubleshoot-consent-issues
[device-code]: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-device-code
[sign-in-logs]: https://learn.microsoft.com/en-us/entra/identity/monitoring-health/howto-troubleshoot-sign-in-errors
[shared-send]: https://learn.microsoft.com/en-us/graph/outlook-send-mail-from-other-user
[azure-cli-grant]: https://github.com/Azure/azure-cli/blob/dev/src/azure-cli/azure/cli/command_modules/role/custom.py#L1172
