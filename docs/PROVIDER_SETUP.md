# Provider configuration

The default Compose project generates fake receipts. The synthetic WhatsApp receiving IDs are `demo-school`, `demo-school4` and `demo-public`. The verification challenge is `synthetic-challenge` and the test HMAC secret is `synthetic-app-secret`. The automated tests use generated senders and local workers.

## Separate deployment with approved credentials

The local Compose file supplies development credentials and always runs the demo seed. Build a separate deployment definition for production. Omit the seed and simulator, supply independent migration and runtime database roles, set APP_ENV=production, DEMO_MODE=false, HTTPS PUBLIC_BASE_URL and both provider modes to live. Mount files read-only on the processes that need them. Worker and API settings are validated at startup.

| Component | Settings and prerequisites |
|---|---|
| FCM HTTP v1 | FCM_PROJECT_ID and Application Default Credentials with messaging permission. For file-backed credentials set GOOGLE_APPLICATION_CREDENTIALS to the mounted path. DEVICE_ENCRYPTION_KEY_FILE contains a Fernet key shared by the API and workers. |
| Passenger app | Build with LIVE_PUSH=true, FIREBASE_API_KEY, FIREBASE_PROJECT_ID, FIREBASE_SENDER_ID and the correct FIREBASE_ANDROID_APP_ID or FIREBASE_IOS_APP_ID. Use separate Firebase app registrations for each environment. Complete the APNs signing, entitlement and Firebase configuration for iOS. |
| WhatsApp Cloud API | Supply META_GRAPH_API_VERSION, META_PUBLIC_PHONE_NUMBER_ID and [dedicated school IDs](SCHOOL_DELIVERY.md) set in the platform console, approved [school pickup and drop-off templates](SCHOOL_WHATSAPP_TEMPLATES.md) and META_PUBLIC_TEMPLATE. The public template uses the bus label and localized stop/ETA text. Supply English and Malayalam variants. |
| WhatsApp secret files | META_APP_SECRET_FILE signs incoming webhook verification, META_VERIFY_TOKEN_FILE authenticates the challenge, META_ACCESS_TOKEN_FILE authenticates outgoing requests. Configure the provider webhook on the deployment's public HTTPS origin. |
| Smart links and map | Set ANDROID_PACKAGE_ID, ANDROID_CERT_SHA256, IOS_TEAM_ID, IOS_BUNDLE_ID and both store URLs for signed releases. Match the app's associated domain to PUBLIC_BASE_URL. Set META_PUBLIC_DISPLAY_NUMBER for the WhatsApp handoff. Supply a licensed MAP_STYLE_URL with attribution on web and as a passenger app build define. |

Rotate provider credentials by provisioning replacements, swapping the mounted files and restarting the affected services. Verify with an authorized test recipient before revoking the old credential. A device encryption key change requires re-encrypting existing tokens with the old key available, or requiring all installations to re-register. Preserve the corresponding key securely for the lifetime of any backups that require it.

The local fake receipt proves that a worker processed a job. Device display, APNs delivery, WhatsApp template approval, verified domain association and store behavior require external testing.
