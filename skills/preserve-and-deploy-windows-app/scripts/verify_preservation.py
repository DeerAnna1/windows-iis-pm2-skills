#!/usr/bin/env python3
"""Capture and compare business files, and scan generated releases for unsafe residue."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ALLOWED_TOP_LEVEL = {"deploy", ".git"}
ALLOWED_FILES = {"ecosystem.config.cjs", ".gitignore"}
TEXT_SUFFIXES = {
    "",
    ".bat",
    ".cjs",
    ".config",
    ".css",
    ".env",
    ".example",
    ".htm",
    ".html",
    ".ini",
    ".js",
    ".json",
    ".jsx",
    ".md",
    ".mjs",
    ".properties",
    ".ps1",
    ".py",
    ".sh",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}
SCAN_PATTERNS = (
    (
        "localhost",
        re.compile(r"(?:https?|wss?)://localhost(?::\d+)?", re.IGNORECASE),
        "Production endpoint still references localhost.",
    ),
    (
        "developer-absolute-path",
        re.compile(r"(?:/Users/[^\s'\"<>]+|/home/[^\s'\"<>]+|[A-Za-z]:[\\/]Users[\\/][^\s'\"<>]+)"),
        "Release contains a developer-machine absolute path.",
    ),
    (
        "possible-secret",
        re.compile(
            r"(?:password|passwd|pwd|secret|token|api[_-]?key|private[_-]?key)\s*"
            r"(?:=|:)\s*['\"]?(?!\s*(?:<|\$\{|$))([A-Za-z0-9_./+=:@-]{8,})",
            re.IGNORECASE,
        ),
        "Release contains a possible concrete secret; review manually.",
    ),
)


def _is_allowed(relative: Path) -> bool:
    if relative.as_posix() in ALLOWED_FILES:
        return True
    return bool(relative.parts and relative.parts[0] in ALLOWED_TOP_LEVEL)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _snapshot_files(root: Path) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if _is_allowed(relative) or path.is_dir():
            continue
        if path.is_symlink():
            files[relative.as_posix()] = {
                "type": "symlink",
                "target": os.readlink(path),
            }
        elif path.is_file():
            files[relative.as_posix()] = {
                "type": "file",
                "size": path.stat().st_size,
                "sha256": _sha256(path),
            }
    return files


def capture(root: Path, snapshot_path: Path) -> dict[str, Any]:
    root = Path(root).resolve()
    snapshot_path = Path(snapshot_path).resolve()
    if not root.is_dir():
        raise ValueError(f"project root does not exist: {root}")
    try:
        snapshot_path.relative_to(root)
    except ValueError:
        pass
    else:
        raise ValueError("preservation snapshot must be stored outside the project directory")
    snapshot = {
        "schemaVersion": 1,
        "projectRootName": root.name,
        "createdAtUtc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "excludedDeploymentPaths": sorted(ALLOWED_TOP_LEVEL | ALLOWED_FILES),
        "files": _snapshot_files(root),
    }
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    return {"status": "captured", "fileCount": len(snapshot["files"]), "snapshot": str(snapshot_path)}


def _read_snapshot(snapshot_path: Path) -> dict[str, Any]:
    try:
        value = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read preservation snapshot: {exc}") from exc
    if not isinstance(value, dict) or value.get("schemaVersion") != 1 or not isinstance(value.get("files"), dict):
        raise ValueError("invalid preservation snapshot schema")
    return value


def verify(root: Path, snapshot_path: Path) -> dict[str, Any]:
    root = Path(root).resolve()
    baseline = _read_snapshot(snapshot_path)
    snapshot_root_name = baseline.get("projectRootName", baseline.get("repositoryRootName"))
    if snapshot_root_name != root.name:
        raise ValueError(
            f"snapshot is for project {snapshot_root_name!r}, not {root.name!r}"
        )
    current = _snapshot_files(root)
    before = baseline["files"]
    before_names = set(before)
    current_names = set(current)
    deleted = sorted(before_names - current_names)
    added = sorted(current_names - before_names)
    modified = sorted(name for name in before_names & current_names if before[name] != current[name])

    probable_moves = []
    unmatched_added = set(added)
    for old_name in deleted:
        old = before[old_name]
        old_identity = (old.get("type"), old.get("sha256"), old.get("target"))
        for new_name in sorted(unmatched_added):
            new = current[new_name]
            new_identity = (new.get("type"), new.get("sha256"), new.get("target"))
            if old_identity == new_identity:
                probable_moves.append({"from": old_name, "to": new_name})
                unmatched_added.remove(new_name)
                break
    blocked = bool(added or deleted or modified)
    return {
        "status": "blocked" if blocked else "passed",
        "added": added,
        "deleted": deleted,
        "modified": modified,
        "probableMoves": probable_moves,
        "note": "Any listed source change requires explicit justification and full regression validation.",
    }


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def scan_release(root: Path) -> dict[str, Any]:
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"release directory does not exist: {root}")
    findings = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 5 * 1024 * 1024:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for kind, pattern, message in SCAN_PATTERNS:
            for match in pattern.finditer(text):
                findings.append(
                    {
                        "kind": kind,
                        "path": path.relative_to(root).as_posix(),
                        "line": _line_number(text, match.start()),
                        "message": message,
                    }
                )
    return {
        "status": "blocked" if findings else "passed",
        "findings": findings,
        "note": "Pattern scanning supplements, but does not replace, manual secret and configuration review.",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    capture_parser = subparsers.add_parser("capture", help="capture a pre-change business-file baseline")
    capture_parser.add_argument("--root", type=Path, default=Path("."))
    capture_parser.add_argument("--snapshot", type=Path, required=True)

    verify_parser = subparsers.add_parser("verify", help="compare business files to a baseline")
    verify_parser.add_argument("--root", type=Path, default=Path("."))
    verify_parser.add_argument("--snapshot", type=Path, required=True)

    scan_parser = subparsers.add_parser("scan", help="scan a generated release for unsafe residue")
    scan_parser.add_argument("--root", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "capture":
            result = capture(args.root, args.snapshot)
        elif args.command == "verify":
            result = verify(args.root, args.snapshot)
        else:
            result = scan_release(args.root)
    except (ValueError, OSError) as exc:
        json.dump({"status": "blocked", "errors": [str(exc)]}, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 2
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if result["status"] in {"captured", "passed"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
