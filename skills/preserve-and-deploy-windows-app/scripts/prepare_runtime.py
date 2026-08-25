#!/usr/bin/env python3
"""Prepare reviewed build outputs as a Windows IIS/PM2 runtime release."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from runtime_plan import git_source, load_plan, safe_source, validate_plan  # noqa: E402
from runtime_render import (  # noqa: E402
    render_ecosystem,
    render_web_config,
    runtime_records,
    write_docs,
    write_environment_examples,
)
from verify_preservation import scan_release  # noqa: E402


GENERATED_DEPLOY_FILES = (
    "manifest.json",
    "checksums.sha256",
    "SERVER-PREREQUISITES.md",
    "IIS-SETUP.md",
    "UPDATE-AND-ROLLBACK.md",
    "RELEASE-REPORT.md",
    "test_server_ports.ps1",
)


def _copy_source(source: Path, destination: Path, artifact_name: str | None = None) -> None:
    if source.is_dir():
        shutil.copytree(source, destination)
    else:
        destination.mkdir(parents=True)
        shutil.copy2(source, destination / (artifact_name or source.name))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_records(stage_root: Path) -> list[dict[str, Any]]:
    records = []
    excluded = {"deploy/manifest.json", "deploy/checksums.sha256"}
    for path in sorted(stage_root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(stage_root).as_posix()
        if relative in excluded:
            continue
        records.append({"path": relative, "size": path.stat().st_size, "sha256": _sha256(path)})
    return records


def _install(stage_root: Path, root: Path, replace: bool) -> None:
    deploy = root / "deploy"
    targets = [deploy / name for name in GENERATED_DEPLOY_FILES]
    targets.extend([deploy / "runtime", deploy / "env", root / "ecosystem.config.cjs"])
    existing = [path for path in targets if path.exists()]
    if existing and not replace:
        raise FileExistsError(
            f"generated deployment targets already exist; review them and rerun with --replace: {existing[0]}"
        )
    deploy.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="preserve-deploy-backup-") as raw_backup:
        backup = Path(raw_backup)
        moved: list[tuple[Path, Path]] = []
        installed: list[Path] = []
        try:
            for target in existing:
                backup_target = backup / target.relative_to(root)
                backup_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(target), str(backup_target))
                moved.append((target, backup_target))
            for source in sorted(stage_root.rglob("*"), key=lambda item: len(item.parts)):
                target = root / source.relative_to(stage_root)
                if source.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
                    installed.append(target)
        except Exception:
            for path in reversed(installed):
                if path.exists():
                    path.unlink()
            for target, backup_target in reversed(moved):
                if target.exists():
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                shutil.move(str(backup_target), str(target))
            raise


def _ensure_runtime_not_ignored(root: Path) -> bool:
    try:
        repository = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return False
    if repository.returncode != 0 or Path(repository.stdout.strip()).resolve() != root.resolve():
        return False

    runtime_files = [path for path in (root / "deploy" / "runtime").rglob("*") if path.is_file()]
    relative_files = [path.relative_to(root).as_posix() for path in runtime_files]

    def check_ignored():
        return subprocess.run(
            ["git", "-C", str(root), "check-ignore", "--stdin"],
            input="".join(f"{path}\n" for path in relative_files),
            check=False,
            capture_output=True,
            text=True,
        )

    check = check_ignored()
    if check.returncode == 1:
        return False
    if check.returncode != 0:
        raise OSError(f"git check-ignore failed: {check.stderr.strip()}")
    gitignore = root / ".gitignore"
    original = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    marker = "# Deployment runtime is intentionally versioned"
    if marker not in original:
        block = f"\n{marker}\n!deploy/\n!deploy/**\n"
        gitignore.write_text(original.rstrip() + block, encoding="utf-8")
    recheck = check_ignored()
    if recheck.returncode == 0:
        raise ValueError(
            "deploy/runtime is still ignored after the safe .gitignore exception; resolve Git ignore rules"
        )
    if recheck.returncode != 1:
        raise OSError(f"git check-ignore failed after .gitignore update: {recheck.stderr.strip()}")
    return True


def _stage_release(stage_root: Path, root: Path, plan: dict, validated: dict):
    stage_deploy = stage_root / "deploy"
    frontend_root = stage_deploy / "runtime" / "frontend"
    backend_root = stage_deploy / "runtime" / "backend"
    frontends = validated["frontends"]
    processes = validated["processes"]
    process_by_name = validated["processByName"]
    multiple_frontends = len(frontends) > 1

    for site in frontends:
        source = safe_source(root, site["source"], f"frontend {site['name']} source")
        destination = frontend_root / site["name"] if multiple_frontends else frontend_root
        _copy_source(source, destination)
        (destination / "web.config").write_text(
            render_web_config(site, process_by_name), encoding="utf-8"
        )
    for process in processes:
        source = safe_source(root, process["source"], f"process {process['name']} source")
        _copy_source(source, backend_root / process["name"], process.get("artifactName"))

    write_environment_examples(stage_deploy, processes)
    shutil.copy2(SCRIPT_DIR / "test_server_ports.ps1", stage_deploy / "test_server_ports.ps1")
    frontend_records, process_records = runtime_records(
        plan["applicationName"], frontends, processes
    )
    write_docs(stage_deploy, plan, frontend_records, process_records)
    (stage_root / "ecosystem.config.cjs").write_text(
        render_ecosystem(processes), encoding="utf-8"
    )
    return frontend_records, process_records


def prepare(root: Path, plan_path: Path, *, replace: bool = False) -> dict[str, Any]:
    root = Path(root).resolve()
    plan = load_plan(Path(plan_path).resolve())
    validated = validate_plan(root, plan)
    source_state = git_source(root)

    with tempfile.TemporaryDirectory(prefix="preserve-deploy-stage-") as raw_stage:
        stage_root = Path(raw_stage)
        frontend_records, process_records = _stage_release(stage_root, root, plan, validated)
        release_scan = scan_release(stage_root)
        if release_scan["status"] != "passed":
            first = release_scan["findings"][0]
            raise ValueError(
                f"unsafe release residue: {first['kind']} at {first['path']}:{first['line']}"
            )
        artifacts = _artifact_records(stage_root)
        checksums = "".join(f"{item['sha256']}  {item['path']}\n" for item in artifacts)
        stage_deploy = stage_root / "deploy"
        (stage_deploy / "checksums.sha256").write_text(checksums, encoding="utf-8")
        manifest = {
            "schemaVersion": 1,
            "applicationName": plan["applicationName"],
            "serverRoot": f"C:/Procurement/Apps/{plan['applicationName']}",
            "source": source_state,
            "build": {
                **plan["build"],
                "createdAtUtc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "hostOs": platform.platform(),
                "hostArchitecture": platform.machine(),
            },
            "target": plan["target"],
            "frontends": frontend_records,
            "processes": process_records,
            "excludedProcesses": validated["excludedProcesses"],
            "persistentDirectories": plan.get("persistentDirectories", []),
            "artifacts": artifacts,
            "validation": plan.get("validation", {}),
        }
        (stage_deploy / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        _install(stage_root, root, replace)
    gitignore_updated = _ensure_runtime_not_ignored(root)
    return {
        "status": "prepared",
        "applicationName": plan["applicationName"],
        "artifactCount": len(artifacts),
        "gitignoreUpdated": gitignore_updated,
        "readiness": "must be decided by the agent after all validation gates",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="replace only previously generated deployment targets after review",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = prepare(args.root, args.plan, replace=args.replace)
    except (ValueError, FileExistsError, OSError) as exc:
        json.dump({"status": "BLOCKED", "errors": [str(exc)]}, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 2
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
