"""Builds dist/vostighard-android-<version>.apk, signed with your release key.

Usage: python -m tools.build_apk

The key lives outside the project, in ~/.config/vostighard (see README, "Publicar la app").
Keep a copy of it: an update signed with another key does not install over the old app.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
ANDROID = PROJECT / "android"
DIST = PROJECT / "dist"
SIGNING = Path.home() / ".config" / "vostighard" / "signing.properties"
STUDIO_JAVA = Path.home() / "android-studio" / "jbr"


def version():
    gradle = (ANDROID / "app" / "build.gradle.kts").read_text()
    return re.search(r'versionName = "([^"]+)"', gradle).group(1)


def main():
    if not SIGNING.is_file():
        sys.exit(f"Falta la clave para firmar: {SIGNING}. Mirá «Publicar la app» en el README.")
    env = dict(os.environ)
    if "JAVA_HOME" not in env and STUDIO_JAVA.is_dir():
        env["JAVA_HOME"] = str(STUDIO_JAVA)
    subprocess.run(["./gradlew", "clean", "assembleRelease", "--console=plain", "-q"], cwd=ANDROID, env=env, check=True)
    apk = ANDROID / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"
    if not apk.is_file():
        sys.exit("Gradle no generó un APK firmado: revisá los datos de signing.properties.")
    DIST.mkdir(exist_ok=True)
    target = DIST / f"vostighard-android-{version()}.apk"
    shutil.copy(apk, target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    print(f"{target}\nsha256: {digest}")


if __name__ == "__main__":
    main()
