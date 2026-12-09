# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare Robolectric 4.17's Maven-local SDK artifacts before hosted JVM tests.

Keep the existing SDK/test roster. Robolectric also loads the highest supported
SDK as its compile-time resource SDK (API 37 on the hosted Java 21 runner).
The normal resolver remains enabled for dependencies outside this warm cache.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROBOLECTRIC_VERSION = "4.17"
SDK_VERSIONS = {
    27: "8.1.0-robolectric-4611349-i7",
    28: "9-robolectric-4913185-2-i7",
    30: "11-robolectric-6757853-i7",
    32: "12.1-robolectric-8229987-i7",
    33: "13-robolectric-9030017-i7",
    35: "15-robolectric-13954326-i7",
    37: "17-robolectric-15733970-i7",
}
REPOSITORIES = (
    "https://repo.maven.apache.org/maven2",
    "https://maven-central.storage-download.googleapis.com/maven2",
)
GROUP_PATH = Path("org/robolectric/android-all-instrumented")


def download(relative: Path, destination: Path) -> None:
    """Bound retries on the canonical endpoint, then its independent GCS mirror."""
    for repository in REPOSITORIES:
        url = f"{repository}/{relative.as_posix()}"
        print(f"Fetching {url}", flush=True)
        try:
            subprocess.run([
                "curl", "--disable", "--fail", "--silent", "--show-error", "--location",
                "--proto", "=https", "--proto-redir", "=https",
                "--connect-timeout", "15", "--max-time", "120",
                "--retry", "2", "--retry-max-time", "150",
                "--output", str(destination), url,
            ], check=True, timeout=280)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            destination.unlink(missing_ok=True)
    raise RuntimeError(f"All Maven repositories failed for {relative}")


def sha512(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha512").hexdigest()


def valid(path: Path, checksum: Path) -> bool:
    if (path.is_symlink() or checksum.is_symlink() or not path.is_file()
            or not checksum.is_file() or not path.stat().st_size
            or checksum.stat().st_size > 256):
        return False
    try:
        expected = checksum.read_text(encoding="ascii").strip().lower()
    except UnicodeError:
        return False
    return bool(re.fullmatch(r"[0-9a-f]{128}", expected)) and sha512(path) == expected


def prepare_artifact(cache: Path, version: str) -> None:
    relative = GROUP_PATH / version
    target = cache / relative
    if version not in SDK_VERSIONS.values():
        raise ValueError(f"Unreviewed SDK artifact: {version}")
    if any(path.is_symlink() for path in (target, *target.parents)):
        raise RuntimeError(f"Unsafe Maven cache directory: {target}")
    target.mkdir(parents=True, exist_ok=True)
    prefix = f"android-all-instrumented-{version}"
    names = [f"{prefix}.pom", f"{prefix}.jar"]
    if all(valid(target / name, target / f"{name}.sha512") for name in names):
        print(f"Verified cached {version}", flush=True)
        return
    # A broken cache must never be trusted by Robolectric's existence-only fast path.
    # Invalidate the jar first; publish it last after all checks have passed.
    for name in reversed(names):
        (target / name).unlink(missing_ok=True)
        (target / f"{name}.sha512").unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=target) as tmp:
        staged = Path(tmp)
        for name in names:
            checksum = f"{name}.sha512"
            download(relative / checksum, staged / checksum)
            download(relative / name, staged / name)
            if not valid(staged / name, staged / checksum):
                raise RuntimeError(f"SHA-512 verification failed: {relative / name}")
        for name in names:
            os.replace(staged / f"{name}.sha512", target / f"{name}.sha512")
            os.replace(staged / name, target / name)
    print(f"Prepared and verified {version}", flush=True)


def prepare(cache: Path) -> None:
    version_source = (ROOT / "versions.gradle").read_text(encoding="utf-8")
    match = re.search(r'^\s*robolectric_version\s*=\s*["\']([^"\']+)["\']', version_source, re.MULTILINE)
    if not match or match.group(1) != ROBOLECTRIC_VERSION:
        raise RuntimeError("Robolectric changed: review the hosted SDK cache roster")
    for version in SDK_VERSIONS.values():
        prepare_artifact(cache, version)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    prepare(args.cache.absolute())


if __name__ == "__main__":
    main()
