# SPDX-License-Identifier: GPL-3.0-or-later
"""Hosted JVM CI24 and preview APK evidence, with SDK-free unit-testable checks."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARDS = 24
SCHEMA = "appmanagerx.ci24.v1"
MODULES = {"app": ":app:testDebugUnitTest", "libcore/compat": ":libcore:compat:testDebugUnitTest"}
JAVA_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
JAVA_TEST = re.compile(r"@(?:org\.junit\.)?Test\b|extends\s+(?:junit\.framework\.)?TestCase\b")
SHA = re.compile(r"[0-9a-f]{40}\Z")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          stdout=subprocess.PIPE, text=True).stdout.strip()


def roster(root: Path) -> list[tuple[str, str]]:
    """Fail closed for a new JVM test root/language or unexpected class naming."""
    items = []
    # Git-tracked test roots only; generated/build output cannot alter membership.
    files = git(root, "ls-files", "-z").split("\0")
    for name in files:
        path = Path(name)
        parts = path.parts
        if "src" not in parts or path.suffix not in (".java", ".kt", ".groovy", ".scala"):
            continue
        i = parts.index("src")
        if len(parts) <= i + 2 or not parts[i + 1].startswith("test"):
            continue
        module = "/".join(parts[:i])
        if module not in MODULES or parts[i+1:i+3] != ("test", "java") or path.suffix != ".java":
            raise ValueError(f"Unreviewed JVM test root: {name}")
        source = (root / path).read_text(encoding="utf-8")
        annotated = bool(JAVA_TEST.search(source))
        named_test = path.name.endswith("Test.java")
        if annotated != named_test:
            raise ValueError(f"Unreviewed test declaration: {name}")
        if not annotated:
            continue
        package = JAVA_PACKAGE.search(source)
        if package is None or tuple(package.group(1).split(".")) != parts[i+3:-1]:
            raise ValueError(f"Test package/path mismatch: {name}")
        if not re.search(r"\bclass\s+" + re.escape(path.stem) + r"\b", source):
            raise ValueError(f"Test class/path mismatch: {name}")
        items.append((module, package.group(1) + "." + path.stem))
    if len(items) < SHARDS or len(set(items)) != len(items):
        raise ValueError("Empty shard or duplicate JVM test class")
    return sorted(items)


def assigned(items: list[tuple[str, str]], shard: int) -> list[tuple[str, str]]:
    if not 1 <= shard <= SHARDS:
        raise ValueError("Shard must be in 1..24")
    return items[shard - 1::SHARDS]


def source_identity(root: Path) -> dict:
    source = git(root, "rev-parse", "HEAD")
    run = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    if not SHA.fullmatch(source) or source != os.environ.get("GITHUB_SHA") or not run.isdecimal() or not attempt.isdecimal():
        raise ValueError("Missing or mismatched hosted CI identity")
    if os.environ.get("GITHUB_REPOSITORY", "").casefold() != "mikeyphw/appmanagerx":
        raise ValueError("Wrong hosted repository")
    return {"schema": SCHEMA, "source": source, "tree": git(root, "rev-parse", "HEAD^{tree}"),
            "run_id": run, "attempt": attempt}


def inspect_report(raw: bytes) -> set[str]:
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("DTD or entity in JUnit report")
    suite = ET.fromstring(raw)
    if suite.tag != "testsuite" or not len(suite.findall("testcase")):
        raise ValueError("Empty or malformed JUnit report")
    if int(suite.attrib.get("failures", "0")) or int(suite.attrib.get("errors", "0")):
        raise ValueError("JUnit suite failed")
    cases = suite.findall("testcase")
    if int(suite.attrib.get("tests", "-1")) != len(cases):
        raise ValueError("JUnit testcase count mismatch")
    classes = set()
    executed = set()
    for case in cases:
        if case.find("failure") is not None or case.find("error") is not None:
            raise ValueError("JUnit test failed")
        name = case.attrib.get("classname", "").split("$", 1)[0].split("[", 1)[0]
        if not name:
            raise ValueError("Missing JUnit testcase class")
        classes.add(name)
        if case.find("skipped") is None:
            executed.add(name)
    if classes != executed:
        raise ValueError("Entire test class was skipped")
    return classes


def verify_reports(directory: Path, expected: list[tuple[str, str]]) -> dict[str, str]:
    found = set()
    hashes = {}
    for path in sorted(directory.rglob("*.xml")):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Nonregular JUnit report")
        rel = path.relative_to(directory).as_posix()
        prefix, sep, filename = rel.rpartition("/")
        if not sep or prefix not in MODULES or not filename.startswith("TEST-"):
            raise ValueError(f"Unexpected report path: {rel}")
        raw = path.read_bytes()
        hashes[rel] = digest(raw)
        found.update((prefix, cls) for cls in inspect_report(raw))
    if found != set(expected):
        raise ValueError(f"JUnit roster mismatch: missing={sorted(set(expected)-found)}, extra={sorted(found-set(expected))}")
    return hashes


def run_shard(root: Path, shard: int, output: Path) -> None:
    identity = source_identity(root)
    all_tests = roster(root)
    expected = assigned(all_tests, shard)
    output.mkdir(parents=True, exist_ok=False)
    for module, task in MODULES.items():
        classes = [cls for mod, cls in expected if mod == module]
        if not classes:
            continue
        reports = root / module / "build/test-results/testDebugUnitTest"
        if reports.exists():
            shutil.rmtree(reports)
        argv = [str(root / "gradlew"), "--no-daemon", "--no-parallel", "--no-build-cache", task]
        for cls in classes:
            argv.extend(["--tests", cls])
        # The Gradle runner owns execution; never swallow a failed exit.
        subprocess.run(argv, cwd=root, check=True)
        dest = output / "reports" / module
        dest.mkdir(parents=True)
        for report in reports.glob("TEST-*.xml"):
            shutil.copyfile(report, dest / report.name)
    hashes = verify_reports(output / "reports", expected)
    if source_identity(root) != identity or roster(root) != all_tests:
        raise ValueError("Source changed during shard")
    (output / "receipt.json").write_text(json.dumps({**identity, "shard": shard,
        "classes": [list(x) for x in expected], "reports": hashes}, sort_keys=True, indent=2) + "\n")


def summarize(root: Path, input_dir: Path, output: Path) -> None:
    identity = source_identity(root)
    all_tests = roster(root)
    expected_dirs = {f"shard-{i}-attempt-{identity['attempt']}" for i in range(1, SHARDS+1)}
    if {p.name for p in input_dir.iterdir()} != expected_dirs:
        raise ValueError("Missing or unexpected shard artifacts")
    all_receipts = {}
    for i in range(1, SHARDS + 1):
        directory = input_dir / f"shard-{i}-attempt-{identity['attempt']}"
        receipt = directory / "receipt.json"
        if directory.is_symlink() or receipt.is_symlink() or {p.name for p in directory.iterdir()} != {"receipt.json", "reports"}:
            raise ValueError("Unexpected shard artifact contents")
        raw = receipt.read_bytes()
        expected = assigned(all_tests, i)
        hashes = verify_reports(directory / "reports", expected)
        want = {**identity, "shard": i, "classes": [list(x) for x in expected], "reports": hashes}
        if json.loads(raw) != want:
            raise ValueError(f"Shard {i} receipt differs from actual evidence")
        all_receipts[str(i)] = digest(raw)
    with output.open("x", encoding="utf-8") as file:
        json.dump({**identity, "status": "PASS", "classes": len(all_tests), "shards": all_receipts,
                   "scope": "debug JVM only", "device_qualified": False, "release_qualified": False}, file, sort_keys=True, indent=2)
        file.write("\n")


def verify_apk(path: Path) -> None:
    """Reject empty/corrupt embedded server payloads and absent ARM64 native code."""
    with zipfile.ZipFile(path) as apk:
        names = apk.namelist()
        if len(names) != len(set(names)) or apk.testzip() is not None:
            raise ValueError("APK archive is corrupt or ambiguous")
        for item in ("AndroidManifest.xml", "classes.dex", "lib/arm64-v8a/libam.so", "lib/arm64-v8a/librun_server.so"):
            if apk.getinfo(item).file_size <= 0:
                raise ValueError(f"Missing or empty APK member: {item}")
        for item in ("assets/am.jar", "assets/main.jar"):
            with zipfile.ZipFile(io.BytesIO(apk.read(item))) as jar:
                if jar.testzip() is not None or not any(n.endswith(".dex") and jar.getinfo(n).file_size > 0 for n in jar.namelist()):
                    raise ValueError(f"Missing or corrupt server DEX: {item}")


def discover_preview_apk(directory: Path) -> Path:
    """Resolve the single ARM64 debug APK from AGP's BuiltArtifacts metadata."""
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Missing or invalid APK output directory: {directory}")
    metadata = directory / "output-metadata.json"
    if metadata.is_symlink() or not metadata.is_file():
        raise ValueError("Missing or invalid AGP APK output metadata")
    info = json.loads(metadata.read_text(encoding="utf-8"))
    if (not isinstance(info, dict) or info.get("version") != 3
            or info.get("artifactType") != {"type": "APK", "kind": "Directory"}
            or info.get("variantName") != "debug"
            or info.get("applicationId") != "io.github.muntashirakon.AppManager.appmanagerx.debug"):
        raise ValueError("Unexpected AGP APK metadata identity")
    elements = info.get("elements")
    if not isinstance(elements, list) or len(elements) != 1:
        raise ValueError("Expected exactly one debug APK output")
    element = elements[0]
    if not isinstance(element, dict):
        raise TypeError("Invalid APK metadata element")
    # AGP can emit a single-output APK with no filters, or an ABI split.
    # In either case the archive check below requires the ARM64 native libraries.
    filters = element.get("filters")
    if not ((element.get("type") == "SINGLE" and filters == [])
            or (element.get("type") == "ONE_OF_MANY"
                and filters == [{"filterType": "ABI", "value": "arm64-v8a"}])):
        raise ValueError("Unexpected debug APK output type or ABI filter")
    filename = element.get("outputFile")
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*\.apk", filename):
        raise ValueError("Unsafe APK output filename")
    apk = directory / filename
    if apk.is_symlink() or not apk.is_file() or apk.stat().st_size == 0:
        raise ValueError(f"Missing or invalid metadata-selected APK: {apk}")
    if {p.name for p in directory.glob("*.apk")} != {filename}:
        raise ValueError("Unexpected extra APK outputs")
    return apk


def verify_preview(directory: Path, output: Path, signer: Path) -> Path:
    """Verify and publish exactly one safe, metadata-selected artifact path."""
    apk = discover_preview_apk(directory)
    # Check archive and signature on the same path before emitting an upload output.
    verify_apk(apk)
    if not signer.is_file() or not os.access(signer, os.X_OK):
        raise ValueError("Missing or non-executable apksigner")
    subprocess.run([str(signer), "verify", "--verbose", str(apk)], check=True, timeout=120)
    # GITHUB_OUTPUT is opened only after every verification gate passes.
    # A canonical relative path under the checkout avoids glob expansion/injection.
    relative = apk.resolve(strict=True).relative_to(ROOT.resolve(strict=True)).as_posix()
    if not re.fullmatch(r"app/build/outputs/apk/debug/[A-Za-z0-9][A-Za-z0-9._+-]*\.apk", relative):
        raise ValueError("Unexpected APK output location")
    with output.open("a", encoding="utf-8") as stream:
        stream.write(f"apk_path={relative}\n")
    print(f"Verified preview APK: {relative}")
    return apk


def verify_sdk() -> None:
    """Fail before Gradle if the provisioned SDK is absent, wrong or unusable."""
    home = os.environ.get("ANDROID_HOME")
    if not home or not Path(home).is_absolute():
        raise ValueError("ANDROID_HOME must identify the provisioned absolute SDK root")
    root = Path(home).resolve(strict=True)
    alternate = os.environ.get("ANDROID_SDK_ROOT")
    if alternate and Path(alternate).resolve(strict=True) != root:
        raise ValueError("ANDROID_HOME and ANDROID_SDK_ROOT disagree")
    manager = shutil.which("sdkmanager")
    if manager is None or not Path(manager).resolve().is_relative_to(root / "cmdline-tools"):
        raise ValueError("sdkmanager is missing from the provisioned SDK command-line tools")
    platform = root / "platforms/android-36/android.jar"
    if not platform.is_file() or not zipfile.is_zipfile(platform):
        raise ValueError(f"Missing or invalid Android API 36 platform: {platform}")
    build = root / "build-tools/36.1.0"
    probes = [
        (Path(manager), [f"--sdk_root={root}", "--version"]),
        (root / "platform-tools/adb", ["version"]),
        (build / "aapt2", ["version"]),
        (build / "d8", ["--version"]),
        (build / "apksigner", ["version"]),
    ]
    for tool, args in probes:
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise ValueError(f"Missing or non-executable Android SDK tool: {tool}")
        subprocess.run([str(tool), *args], check=True, timeout=60)
    print("Android API 36, Build Tools 36.1.0 and SDK executables verified")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("shard")
    run.add_argument("shard", type=int)
    run.add_argument("output", type=Path)
    summary = sub.add_parser("summary")
    summary.add_argument("input", type=Path)
    summary.add_argument("output", type=Path)
    apk = sub.add_parser("apk")
    apk.add_argument("path", type=Path)
    preview = sub.add_parser("preview")
    preview.add_argument("directory", type=Path)
    preview.add_argument("output", type=Path)
    preview.add_argument("signer", type=Path)
    sub.add_parser("roster")
    sub.add_parser("sdk")
    args = parser.parse_args()
    if args.action == "shard":
        run_shard(ROOT, args.shard, args.output)
    elif args.action == "summary":
        summarize(ROOT, args.input, args.output)
    elif args.action == "apk":
        verify_apk(args.path)
        print("Preview APK archive, ARM64 libraries and server DEX verified")
    elif args.action == "preview":
        verify_preview(args.directory, args.output, args.signer)
    elif args.action == "sdk":
        verify_sdk()
    else:
        print(json.dumps(roster(ROOT), indent=2))


if __name__ == "__main__":
    main()
