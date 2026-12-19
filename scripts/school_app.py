"""Prepare an isolated school variant without modifying the shared Flutter project."""

import argparse
import json
import plistlib
import re
import shutil
from pathlib import Path
from uuid import UUID
from xml.sax.saxutils import escape

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("tenant", type=UUID)
parser.add_argument("name")
parser.add_argument("package")
parser.add_argument("destination", type=Path)
parser.add_argument(
    "--assets", type=Path, help="Native icon and splash PNGs in project-relative paths"
)
args = parser.parse_args()
if not re.fullmatch(
    r"[A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z][A-Za-z0-9]*){2,}", args.package
):
    parser.error("Provide a reverse-domain application ID")
if not args.name.strip() or args.package == "in.codeless.transit.passenger":
    parser.error("A school name and distinct application ID are required")

root = Path(__file__).resolve().parents[1]
target = args.destination.resolve()
source = root / "apps/passenger-mobile"
if target.is_relative_to(source) or target.is_relative_to(root / "packages"):
    parser.error("Generate outside the source projects")
target.mkdir(parents=True, exist_ok=False)
app = target / "apps/passenger-mobile"
ignore = shutil.ignore_patterns(
    "build",
    ".dart_tool",
    ".gradle",
    ".idea",
    "*.jks",
    "*.keystore",
    "key.properties",
    "google-services.json",
    "GoogleService-Info.plist",
    "Pods",
    "ephemeral",
    "local.properties",
    "Generated.xcconfig",
    "flutter_export_environment.sh",
    ".flutter-plugins-dependencies",
)
shutil.copytree(source, app, ignore=ignore)
for package in ("transit_api", "transit_models", "transit_ui"):
    shutil.copytree(
        root / "packages" / package, target / "packages" / package, ignore=ignore
    )

android = app / "android/app"
gradle = android / "build.gradle.kts"
gradle.write_text(
    gradle.read_text().replace(
        'applicationId = "in.codeless.transit.passenger"',
        f'applicationId = "{args.package}"',
    )
)
manifest = android / "src/main/AndroidManifest.xml"
xml = re.sub(
    r'<intent-filter android:autoVerify="true">.*?</intent-filter>',
    "",
    manifest.read_text(),
    flags=re.DOTALL,
)
xml = xml.replace("Transit Passenger", escape(args.name, {'"': "&quot;"}))
manifest.write_text(
    xml.replace('<uses-permission android:name="android.permission.CAMERA" />', "")
)
for launch in android.glob("src/main/res/drawable*/launch_background.xml"):
    launch.write_text(
        launch.read_text().replace(
            "</layer-list>",
            '<item><bitmap android:gravity="center" android:src="@mipmap/ic_launcher"/></item></layer-list>',
        )
    )

ios = app / "ios/Runner"
project = app / "ios/Runner.xcodeproj/project.pbxproj"
project.write_text(
    project.read_text().replace("in.codeless.transit.passenger", args.package)
)
for file, remove in [
    ("Info.plist", "NSCameraUsageDescription"),
    ("Runner.entitlements", "com.apple.developer.associated-domains"),
]:
    path = ios / file
    data = plistlib.loads(path.read_bytes())
    data.pop(remove, None)
    if file == "Info.plist":
        data["CFBundleDisplayName"] = args.name
    path.write_bytes(plistlib.dumps(data))
if args.assets:
    for pattern in (
        "android/app/src/main/res/mipmap-*/ic_launcher.png",
        "ios/Runner/Assets.xcassets/*.appiconset/*.png",
        "ios/Runner/Assets.xcassets/LaunchImage.imageset/*.png",
    ):
        for icon in app.glob(pattern):
            shutil.copyfile(args.assets / icon.relative_to(app), icon)

# Default to the school-only home even if a later build omits its defines file.
home = app / "lib/school_home.dart"
dart_name = json.dumps(args.name, ensure_ascii=False).replace("$", r"\$")
home.write_text(
    home.read_text()
    .replace(
        "String.fromEnvironment('SCHOOL_TENANT_ID')",
        f"String.fromEnvironment('SCHOOL_TENANT_ID', defaultValue:'{args.tenant}')",
    )
    .replace("'School transport'", dart_name)
)
if str(args.tenant) not in home.read_text():
    raise RuntimeError("School tenant was not embedded")
print(app)
