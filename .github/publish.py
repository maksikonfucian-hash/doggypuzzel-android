import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def version_parts(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid Android release version")
    return tuple(map(int, version.split(".")))


def publish():
    version, expected_hash = Path("android-release.txt").read_text().splitlines()
    current = version_parts(version)
    if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        raise ValueError("Invalid SHA-256")
    repo = os.environ["GITHUB_REPOSITORY"]
    releases = json.loads(gh("api", "--paginate", "--slurp", f"repos/{repo}/releases?per_page=100"))
    tag = f"v{version}"
    draft = False
    for page in releases:
        for release in page:
            if release["prerelease"]:
                continue
            if release["tag_name"] == tag:
                draft = release["draft"]
                if not draft:
                    if any(a["name"] == "DoggyPuzzel.apk" and a["digest"] == "sha256:" + expected_hash for a in release["assets"]):
                        print(f"{tag} is already published")
                        return
                    raise ValueError("Published APK has a different checksum")
            if not release["draft"] and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", release["tag_name"]):
                if version_parts(release["tag_name"][1:]) > current:
                    print("A newer Android release is already public")
                    return

    url = subprocess.check_output([
        "openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "150000",
        "-pass", "env:DELIVERY_PASSWORD", "-in", "android-download.enc",
    ], text=True).strip()
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "release-assets.githubusercontent.com":
        raise ValueError("Unexpected download location")
    with tempfile.TemporaryDirectory() as tmp:
        apk = Path(tmp) / "DoggyPuzzel.apk"
        with urlopen(url, timeout=120) as source, apk.open("wb") as target:
            shutil.copyfileobj(source, target)
        with apk.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected_hash:
                raise ValueError("Downloaded APK checksum mismatch")
        if not draft:
            gh("release", "create", tag, "--repo", repo, "--target", "main", "--draft",
               "--title", f"DoggyPuzzel {version}", "--notes", f"DoggyPuzzel для Android, версия {version}.")
        gh("release", "upload", tag, str(apk), "--repo", repo, "--clobber")
        gh("release", "edit", tag, "--repo", repo, "--draft=false", "--latest")
        print(f"Published {tag}")


if __name__ == "__main__":
    publish()
