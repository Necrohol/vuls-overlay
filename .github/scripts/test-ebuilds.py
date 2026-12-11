#!/usr/bin/env python3
"""Run ebuildtester for ebuilds changed in a patch or worktree."""

import argparse
import os
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ATOM_RE = re.compile(r"[A-Za-z0-9+_.-]+/[A-Za-z0-9+_.-]+\Z")


def changed_files(base: str | None, head: str | None, all_ebuilds: bool, worktree: bool) -> set[str]:
    if all_ebuilds:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "*.ebuild"],
            check=True,
            capture_output=True,
            text=True,
        )
        return set(result.stdout.splitlines())
    if worktree:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "diff", "--name-only", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
        files = set(result.stdout.splitlines())
        untracked = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "--others", "--exclude-standard"],
            check=True,
            capture_output=True,
            text=True,
        )
        files.update(untracked.stdout.splitlines())
        return files
    if not base:
        raise ValueError("A base commit is required unless --all or --worktree is used")
    result = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--name-only", "--diff-filter=ACMRT", base, head or "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return set(result.stdout.splitlines())


def atoms_for(files: set[str]) -> list[str]:
    atoms = set()
    for filename in files:
        path = Path(filename)
        if path.suffix != ".ebuild" or len(path.parts) != 3 or not (ROOT / path).is_file():
            continue
        atom = f"{path.parts[0]}/{path.parts[1]}"
        if not ATOM_RE.fullmatch(atom):
            raise ValueError(f"Invalid package path for an ebuild: {filename!r}")
        atoms.add(atom)
    return sorted(atoms)


def main() -> None:
    parser = argparse.ArgumentParser()
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--base")
    scope.add_argument("--all", action="store_true")
    scope.add_argument("--worktree", action="store_true")
    parser.add_argument("--head")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--portage-dir")
    parser.add_argument("--atoms")
    args = parser.parse_args()

    atoms = args.atoms.split() if args.atoms is not None else atoms_for(
        changed_files(args.base, args.head, args.all, args.worktree)
    )
    for atom in atoms:
        if not ATOM_RE.fullmatch(atom):
            raise ValueError(f"Invalid package atom: {atom!r}")
    if len(atoms) != len(set(atoms)):
        raise ValueError("Duplicate package atoms were provided")

    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a") as stream:
            stream.write(f"atoms={' '.join(atoms)}\n")
    print("Ebuild QA targets: " + (", ".join(atoms) if atoms else "none"))

    if not args.run or not atoms:
        return
    if not args.portage_dir:
        parser.error("--portage-dir is required with --run")
    command = [
        "ebuildtester",
        "--portage-dir", args.portage_dir,
        "--overlay-dir", str(ROOT),
        "--update",
        "--unstable",
        "--pull",
        "--rm",
        "--batch",
        "--threads", "2",
        "--atom", *atoms,
    ]
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
