# School bus reminders

Use the guardian's chosen language. These drafts omit student names and work for siblings travelling together. The school route direction is relative to the school. Confirm this convention for existing routes before enabling the new templates.

## Pickup · inbound · school_pickup_reminder

**English (en)**

Your child's bus ({{1}}) will reach {{2}} in about {{3}}. Please have your child ready for pickup.

**മലയാളം (ml)**

കുട്ടിയെ കയറ്റാൻ സ്‌കൂൾ ബസ് ({{1}}) {{2}} സ്റ്റോപ്പിൽ ഏകദേശം {{3}} എത്തും. കുട്ടിയെ തയ്യാറാക്കി നിർത്തണേ.

## Drop-off · outbound · school_dropoff_reminder

**English (en)**

Your child's bus ({{1}}) will reach {{2}} in about {{3}}. Please be at the stop to meet your child.

**മലയാളം (ml)**

കുട്ടിയെ ഇറക്കാൻ സ്‌കൂൾ ബസ് ({{1}}) {{2}} സ്റ്റോപ്പിൽ ഏകദേശം {{3}} എത്തും. കുട്ടിയെ കൂട്ടാൻ സ്റ്റോപ്പിൽ എത്തണേ.

## Body parameters

| Slot | Source | English sample | Malayalam sample |
|---|---|---|---|
| 1 | Vehicle label | Bus 7 | Bus 7 |
| 2 | Assigned stop in guardian language | Market Junction | മാർക്കറ്റ് ജങ്ഷൻ |
| 3 | Rounded-up ETA with units | 5 minutes | 5 മിനിറ്റിൽ |

The delivery worker calculates the duration from remaining distance and estimated speed. A one-minute estimate uses “1 minute” in English. Keep each duration in a single parameter. The approved body text lives at the provider. The application sends the template name, language and these three values.

## Rollout

Have the school review both versions and confirm that the stop names fit the surrounding wording. Obtain approval for both languages on the relevant WhatsApp account. Set both `META_SCHOOL_PICKUP_TEMPLATE` and `META_SCHOOL_DROPOFF_TEMPLATE` to the approved names and restart the API and workers together. A partial pair fails live startup validation. Existing live deployments can keep `META_SCHOOL_TEMPLATE` alone for the previous two-parameter message until the pair is ready. Private operator alerts continue using `META_PUBLIC_TEMPLATE`.

Fake mode exercises both new messages without contacting Meta. No live templates were submitted or sent during development.
