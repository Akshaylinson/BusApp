#!/usr/bin/env bash
# Run from any directory. Use the same public URL in Compose and Flutter.
set -euo pipefail
cd "$(dirname "$0")/.."
style=${MAP_STYLE_URL:-$(sed -n 's/^MAP_STYLE_URL=//p' .env 2>/dev/null || true)}
case "$style" in
  http://*/tiles/styles/light/style.json|https://*/tiles/styles/light/style.json) ;;
  *) echo 'Set MAP_STYLE_URL to your absolute /tiles/styles/light/style.json URL first.' >&2; exit 1 ;;
esac
mkdir -p tiles
work=$(mktemp -d "$PWD/tiles/.setup.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
pmtiles() {
  docker compose run --rm --no-deps -T --user "$(id -u):$(id -g)" -v "$work:/work" tiles "$@"
}
if [[ ! -s tiles/kerala.pmtiles || ${REFRESH_MAP:-0} == 1 ]]; then
  build=${PROTOMAPS_BUILD:-$(curl -fsSL https://build-metadata.protomaps.dev/builds.json |
    python3 -c 'import sys,json;print(max(i["key"] for i in json.load(sys.stdin) if i["key"].endswith(".pmtiles")))')}
  [[ "$build" =~ ^[0-9]{8}\.pmtiles$ ]]
  pmtiles extract "https://build.protomaps.com/$build" /work/kerala.pmtiles --bbox=74.8,8.1,77.5,12.81
  pmtiles verify /work/kerala.pmtiles
  mv "$work/kerala.pmtiles" tiles/
  echo "$build" >tiles/build.txt
else
  pmtiles verify /tiles/kerala.pmtiles
fi

assets=028c18f713baecad011301ff7a69acc39bcc2ae7
if [[ ! -e tiles/assets/.revision || $(cat tiles/assets/.revision) != "$assets" ]]; then
  curl -fsSL --retry 3 "https://codeload.github.com/protomaps/basemaps-assets/zip/$assets" -o "$work/assets.zip"
  unzip -q "$work/assets.zip" -d "$work"
  mkdir -p tiles/assets
  cp -R "$work/basemaps-assets-$assets"/{fonts,sprites} tiles/assets/
  echo "$assets" >tiles/assets/.revision
fi
npm install --prefix "$work" --ignore-scripts --no-audit --no-fund @protomaps/basemaps@5.7.2
mkdir -p tiles/assets/styles/light
NODE_PATH="$work/node_modules" node scripts/map_style.cjs "$style" >"$work/style.json"
mv "$work/style.json" tiles/assets/styles/light/
echo "Prepared $style"
