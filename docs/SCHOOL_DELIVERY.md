# School delivery and rollout

A school selects one active channel. The platform owns the Meta integration and the Firebase project. Schools never enter provider credentials. A private operator's recurring journeys continue to use FCM. Private QR riders can opt into one WhatsApp destination reminder. The existing one-time app reminder remains available through FCM.

| School choice | Setup | Guardian experience |
|---|---|---|
| 1 · Branded app | Register the school package, build the school variant and pair each verified guardian. | FCM arrival alerts and an authenticated live view of assigned buses and stops. |
| 3 · Dedicated WhatsApp | Acquire a platform-managed number, complete provider setup and assign its Meta phone number ID to exactly one school. | School-specific alerts and menus, including sibling choices, and a private browser link. |

## Upgrade an existing installation

1. Schedule a quiet window with no active school trips. Back up PostgreSQL and verify the restore. Stop the previous application and workers before applying Alembic revisions through `013_stop_references` (includes `011_school_channels`). The rollback procedure is to restore the previous backup and application together.
2. Existing schools start in app mode with no paired devices. **School alerts cannot reach guardians until setup is complete.** The migration invalidates prior tracking grants, cancels outstanding school alerts and retires shared school chat state. It cannot infer a dedicated number from the old global setting. Fresh demo seeds configure Orchid with `demo-school` and Hillview with `demo-school4`. Reseeding preserves existing tenant choices.
3. In the platform console, open the institution's **School delivery** controls. Record the school UUID. For WhatsApp, enter its unique Meta phone number ID, select WhatsApp and save. Keep the public ID reserved. A school admin can select a provisioned method under **Guardian alerts**. The server audits changes. Switching channels removes device registrations, cancels queued school alerts and invalidates existing links and chat state. Changing the number also clears chats, grants and pending school alerts. Re-pair guardians when returning to app delivery.
4. Verify consent, assignments and provider setup before service resumes. Keep platform secrets in mounted files as described in [provider setup](PROVIDER_SETUP.md). One platform access token must be authorized for all managed numbers. The public number remains in `META_PUBLIC_PHONE_NUMBER_ID`. Check provider limits for each deployment. Dedicated routing alone does not establish independent quotas or guarantee peak delivery.

## Build a school variant

The following creates an isolated Hillview demo project in a new directory. It leaves the public passenger project untouched. Use SDK 37 and JDK 21 for the Android build.

```bash
python3 scripts/school_app.py cf0c20b1-946d-5a5c-bce6-3442653f6856 \
  "Hillview Demo School" in.codeless.hillview /tmp/hillview-demo
cd /tmp/hillview-demo/apps/passenger-mobile
flutter build apk --debug --dart-define=API_BASE_URL=http://10.0.2.2:8080/api/v1
```

Replace the UUID, display name, application ID and output directory per school. Optional `--assets PATH` takes a directory containing pre-sized PNGs with the same relative paths and filenames as the passenger project's Android `mipmap-*/ic_launcher.png` and iOS `AppIcon.appiconset` and `LaunchImage.imageset`. Android uses the launcher artwork for its splash. Without artwork the build uses template assets. The helper removes the public bus link association. For development only, `SCHOOL_TENANT_ID` and `SCHOOL_NAME` Dart defines can preview the school view in the shared project.

For release, configure store signing, school-specific Firebase app registrations within the server's project, APNs, HTTPS API_BASE_URL, MAP_STYLE_URL and the [live push defines](PROVIDER_SETUP.md). Debug builds default to push disabled. The map requires a configured style. Build iOS on macOS. Never distribute a debug-signed build as a release.

In the school console verify guardian consent, then choose **Pair device**. Privately provide the one-use code to that guardian. It expires after 15 minutes. Successful redemption replaces the guardian's previous device session. Each guardian record supports one active device. Revocation clears pairing, session, token and grant access. The tenant UUID identifies the school and grants no access by itself.

## Tracking and operational checks

- Send TRACK to the school's own number. The same sender at another school gets a separate menu, language and pause state. A link can be exchanged once within 90 minutes. Redemption starts a 90-minute session. The browser checks every two minutes and renews within the final five minutes while authorized. Trip end, revocation, holidays and assignment validity are checked on live reads.
- Both dispatcher containers compete for an eight-second Redis lease. Per-instance health and the current leader heartbeat are separate. PostgreSQL job locks, expiry and worker rechecks remain necessary. A host or Redis outage can still interrupt both replicas.
- The shared WebSocket admission limit defaults to 1,000. Leases expire after 45 seconds without renewal. Benchmark the intended workload before raising the limit. A configured ceiling is not measured throughput.
- GPS matching uses a 90 m base tolerance, twice reported accuracy when larger, and a stronger direction penalty from 0.8 m/s. Test noisy urban roads and missed stops before release. A late WhatsApp subscription can join an existing approach with a live estimate of 10–600 seconds, bounded by the remaining alert lifetime. A future ordinary approach still triggers when no event exists.
- Driver uploads use 5 seconds within 300 m of an upcoming stop. Otherwise the server recommends 10 seconds above 2 m/s and 30 seconds at or below 2 m/s. Android defers native stream changes while backgrounded. A stationary heartbeat preserves freshness, and iOS can fall back to precise location if a reduced-accuracy fix exceeds 70 m. Test lock screen, battery, permission changes, connectivity loss and restart on physical devices. Battery warnings appear below 20% during trips.

## School transport setup

1. In the fleet console open **Import stops from CSV** next to the single-stop form. Download the header, fill a UTF-8 file or paste the rows, then preview. A valid example follows below.
2. Fix any highlighted row and preview again. Import accepts up to 2,000 rows and 500,000 characters. A reference is unique within a school. Exact repeats are skipped. Reused references with different data or archived stops block the whole import. Manually entered stops without a reference remain separate.
3. Choose **Inbound · Pickup** for trips to school and **Outbound · Drop-off** for trips home. See the [WhatsApp reminder drafts](SCHOOL_WHATSAPP_TEMPLATES.md).
4. Open **Current assignments** to check the student, guardian, bus, route, departure, stop occurrence and dates. Confirm **Remove** to end that assignment. Siblings and other assignments stay in place.
5. The paired app lists each child separately. Authorized tracking includes the assigned route line. Compile with a licensed `MAP_STYLE_URL` to display it.

```csv
reference,name,name_ml,locality,latitude,longitude
S01,Market Junction,മാർക്കറ്റ് ജങ്ഷൻ,Kochi,10.013,76.284
S02,Bridge,പാലം,Kochi,10.021,76.290
```
