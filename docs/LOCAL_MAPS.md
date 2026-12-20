# Self-hosted Kerala maps

The laptop runs the tile server on the private Compose network. Caddy serves a MapLibre style, fonts, sprites and vector tiles on the same origin as the API. The default light style uses English labels, shows OpenStreetMap attribution and contains no hosted tile or font dependencies. The archive covers the rectangle from 74.8° E, 8.1° N to 77.5° E, 12.81° N including adjacent parts of other states. Zoom levels 0–15 are stored locally and MapLibre can overzoom.

## Prepare a checkout

Use Docker Compose, Node.js with npm, Bash, Python 3, curl and unzip. In the root `.env` set the URL clients can reach. The example works on the laptop and on an Android device with port forwarding.

```dotenv
MAP_STYLE_URL=http://127.0.0.1:8080/tiles/styles/light/style.json
```

Run the following from the repository root.

```bash
./scripts/setup_maps.sh
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:8080/api/v1/public/links
```

Setup extracts the regional archive from the [Protomaps build channel](https://maps.protomaps.com/builds), verifies it and stages [basemap assets](https://github.com/protomaps/basemaps-assets) and a light style. Allow several hundred megabytes of bandwidth for setup. The generated `tiles/` directory is ignored by Git. Existing archives are reused. Set `REFRESH_MAP=1` to replace one. Use `PROTOMAPS_BUILD=YYYYMMDD.pmtiles` to select an available build. Restart the tiles container after replacing an archive. Keep the generated font license and OpenStreetMap attribution intact.

Use an externally reachable HTTPS URL in production. After changing the origin, rerun setup, recreate the API and rebuild the mobile clients. Browser clients read the style URL from `/api/v1/public/links`. Leave it empty to disable maps. The editor retains its canvas preview.

## Android development

```bash
adb reverse tcp:8080 tcp:8080
map_url=$(sed -n 's/^MAP_STYLE_URL=//p' .env)
cd apps/passenger-mobile
flutter build apk --debug --dart-define=API_BASE_URL=http://127.0.0.1:8080/api/v1 --dart-define="MAP_STYLE_URL=$map_url"
```

Run the same Flutter build in the [generated school project](SCHOOL_DELIVERY.md) using the same URL values. The driver uploads locations and has no map view. USB forwarding must be restored after reconnecting. Each device still needs a connection to the gateway.

## Check the result

- In the admin console open **Create directional route**, then choose a published source route. Look for the road background, route and numbered stops.
- Public tracking shows a map during an active private trip. The passenger and paired school apps require a visible GPS fix. Offline buses have no marker.
- Run `make smoke` to check tile and asset responses when the files are present. Run `CHROME_BIN=/usr/bin/google-chrome npx playwright test tests/browser/maps.spec.ts` against the configured demo to check both web surfaces. The live map browser test supplies a synthetic trip without starting a departure.
- The tile server has no exposed host port. Caddy only forwards numeric vector tile paths and serves local style assets. Downloading the full archive via the public gateway is disabled.
