#!/usr/bin/env python3
"""Prepare reviewable ebuild bumps for supported Vuls Go modules."""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
STATE_FILE = ROOT / ".github" / "upstream-release-state.json"
RELEASES = {
    "future-architect/vuls": None,
    "vulsio/go-cve-dictionary": None,
    "vulsio/go-exploitdb": None,
    "vulsio/gost": None,
    "vulsio/goval-dictionary": None,
    "vulsio/go-msfdb": {
        "category": "dev-go",
        "package": "go-msfdb",
        "go_dir": ".",
    },
    "ishiDACo/vulsrepo": {
        "category": "www-apps",
        "package": "vulsrepo",
        "go_dir": "server",
    },
}
VERSION_RE = re.compile(r"v?(?P<version>[0-9]+(?:\.[0-9]+)+)\Z")
EBUILD_RE = re.compile(r"(?P<package>.+)-(?P<version>[0-9]+(?:\.[0-9]+)+)\.ebuild\Z")


def fetch_bytes(url: str, *, github: bool = False) -> bytes:
    headers = {"User-Agent": "vuls-overlay-release-tracker"}
    if github:
        headers["Accept"] = "application/vnd.github+json"
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
    request = Request(url, headers=headers)
    with urlopen(request, timeout=120) as response:
        return response.read()


def release_for(repository: str) -> tuple[str, tuple[int, ...]]:
    url = f"https://api.github.com/repos/{repository}/releases/latest"
    try:
        release = json.loads(fetch_bytes(url, github=True))
    except HTTPError as error:
        raise RuntimeError(f"Unable to read latest release for {repository}: {error}") from error
    tag = release.get("tag_name", "")
    match = VERSION_RE.fullmatch(tag)
    if not match:
        raise ValueError(f"{repository} has an unsupported release tag: {tag!r}")
    version = match.group("version")
    if tag != f"v{version}":
        raise ValueError(f"{repository} uses an unexpected release tag format: {tag!r}")
    return tag, tuple(int(part) for part in version.split("."))


def package_ebuilds(package_dir: Path, package: str) -> list[tuple[tuple[int, ...], Path]]:
    result = []
    for path in package_dir.glob(f"{package}-*.ebuild"):
        match = EBUILD_RE.fullmatch(path.name)
        if match and match.group("package") == package:
            result.append((tuple(int(part) for part in match.group("version").split(".")), path))
    return sorted(result)


def parse_go_sum(contents: str) -> list[str]:
    entries = set()
    for line in contents.splitlines():
        fields = line.split()
        if len(fields) < 2:
            raise ValueError(f"Invalid go.sum line: {line!r}")
        entries.add(f"{fields[0]} {fields[1]}")
    if not entries:
        raise ValueError("The upstream Go module has an empty go.sum")
    return sorted(entries)


def replace_ego_sum(template: str, entries: list[str]) -> str:
    block = "EGO_SUM=(\n" + "".join(f'\t"{entry}"\n' for entry in entries) + ")"
    updated, count = re.subn(r"(?ms)^EGO_SUM=\(\n.*?^\)", block, template, count=1)
    if count != 1 or "go-module_set_globals" not in updated:
        raise ValueError("The ebuild template does not have a supported go-module EGO_SUM")
    return updated


def escaped_module_path(module: str) -> str:
    return re.sub(r"[A-Z]", lambda match: "!" + match.group().lower(), module)


def distfile_for(entry: str) -> tuple[str, str]:
    module, version_file = entry.split()
    is_mod = version_file.endswith("/go.mod")
    version = version_file[:-7] if is_mod else version_file
    extension = "mod" if is_mod else "zip"
    relative_uri = f"{escaped_module_path(module)}/@v/{version}.{extension}"
    return relative_uri.replace("/", "%2F"), relative_uri


def manifest_line(kind: str, filename: str, contents: bytes) -> str:
    return (
        f"{kind} {filename} {len(contents)} BLAKE2B "
        f"{hashlib.blake2b(contents, digest_size=64).hexdigest()} "
        f"SHA512 {hashlib.sha512(contents).hexdigest()}"
    )


def extract_archive(archive: bytes, destination: Path) -> Path:
    root_names = set()
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts or not path.parts:
                raise ValueError(f"Unsafe path in source archive: {member.name!r}")
            root_names.add(path.parts[0])
            target = destination.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is None:
                    raise ValueError(f"Unable to read source archive member {member.name!r}")
                with source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
            else:
                raise ValueError(f"Unsupported source archive member: {member.name!r}")
    if len(root_names) != 1:
        raise ValueError("Expected one top-level directory in source archive")
    return destination / next(iter(root_names))


def module_dependencies(source: Path, go_dir: str) -> list[str]:
    module_dir = source / go_dir
    go_sum = module_dir / "go.sum"
    if not go_sum.exists():
        subprocess.run(["go", "mod", "tidy"], cwd=module_dir, check=True)
    return parse_go_sum(go_sum.read_text())


def add_package_bump(repository: str, release_tag: str, version: str) -> str:
    package_info = RELEASES[repository]
    package = package_info["package"]
    package_dir = ROOT / package_info["category"] / package
    ebuilds = package_ebuilds(package_dir, package)
    if not ebuilds:
        raise FileNotFoundError(f"No ebuild template found in {package_dir}")

    latest_version, template_path = ebuilds[-1]
    if tuple(int(part) for part in version.split(".")) <= latest_version:
        return ""
    template = template_path.read_text()
    if "${PV}" not in template:
        raise ValueError(f"{template_path} must use PV in its source URI")

    archive_name = f"{package}-{version}.tar.gz"
    archive_url = f"https://codeload.github.com/{repository}/tar.gz/refs/tags/{release_tag}"
    archive = fetch_bytes(archive_url)
    with tempfile.TemporaryDirectory(prefix="vuls-overlay-bump-") as temp_dir:
        source_root = extract_archive(archive, Path(temp_dir))
        dependencies = module_dependencies(source_root, package_info["go_dir"])

    new_ebuild = package_dir / f"{package}-{version}.ebuild"
    new_ebuild.write_text(replace_ego_sum(template, dependencies))

    manifest_path = package_dir / "Manifest"
    records = {
        line.split()[1]: line
        for line in manifest_path.read_text().splitlines()
        if line.startswith("DIST ")
    } if manifest_path.exists() else {}
    records[archive_name] = manifest_line("DIST", archive_name, archive)
    for entry in dependencies:
        filename, relative_uri = distfile_for(entry)
        contents = fetch_bytes(f"https://proxy.golang.org/{relative_uri}")
        records[filename] = manifest_line("DIST", filename, contents)
    manifest_path.write_text("\n".join(records[name] for name in sorted(records)) + "\n")
    print(f"Prepared {new_ebuild.relative_to(ROOT)} from {release_tag}")
    return f"{package_info['category']}/{package}"


def write_github_outputs(changed: bool, atoms: list[str]) -> None:
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a") as stream:
            stream.write(f"changed={'true' if changed else 'false'}\n")
            stream.write(f"atoms={' '.join(atoms)}\n")


def write_summary(rows: list[tuple[str, str, str]]) -> None:
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary:
        return
    lines = [
        "## Vuls upstream release check",
        "",
        "| Upstream | Latest release | Handling |",
        "| --- | --- | --- |",
    ]
    lines.extend(f"| `{repo}` | `{tag}` | {handling} |" for repo, tag, handling in rows)
    with Path(summary).open("a") as stream:
        stream.write("\n".join(lines) + "\n")


def main() -> None:
    previous = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    current = {}
    rows = []
    atoms = []

    for repository, package_info in RELEASES.items():
        tag, version_parts = release_for(repository)
        current[repository] = tag
        handling = "manual ebuild/dependency review"
        if package_info:
            version = ".".join(str(part) for part in version_parts)
            atom = add_package_bump(repository, tag, version)
            if atom:
                atoms.append(atom)
                handling = f"candidate ebuild for `{atom}`"
            else:
                handling = "already packaged"
        rows.append((repository, tag, handling))
        print(f"{repository}: {tag} ({handling})")

    state_changed = current != previous
    if state_changed:
        STATE_FILE.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n")
    write_summary(rows)
    write_github_outputs(state_changed or bool(atoms), sorted(set(atoms)))


if __name__ == "__main__":
    main()
