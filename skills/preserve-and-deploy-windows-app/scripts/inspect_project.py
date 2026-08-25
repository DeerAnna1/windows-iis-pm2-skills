#!/usr/bin/env python3
"""Read-only repository reconnaissance and deployment port-contract validation."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable


SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
    "node_modules",
    "vendor",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".next",
}
WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
FRONTEND_PACKAGES = {
    "vite",
    "react",
    "react-dom",
    "vue",
    "@angular/core",
    "next",
    "nuxt",
    "svelte",
    "@sveltejs/kit",
}
BACKEND_PACKAGES = {
    "express",
    "fastify",
    "koa",
    "hapi",
    "@nestjs/core",
    "socket.io",
    "ws",
}
PERSISTENT_NAMES = {
    "upload",
    "uploads",
    "log",
    "logs",
    "cache",
    "data",
    "database",
    "storage",
}


def validate_application_name(name: str) -> str:
    """Validate without modifying or sanitizing a repository-derived name."""
    if not name or name in {".", ".."}:
        raise ValueError("applicationName is empty or not a usable Windows directory name")
    if len(name) > 255 or name[-1] in {" ", "."}:
        raise ValueError(f"{name!r} is not a usable Windows directory name")
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise ValueError(f"{name!r} is not a usable Windows directory name")
    if name.split(".", 1)[0].upper() in WINDOWS_RESERVED:
        raise ValueError(f"{name!r} is a reserved Windows directory name")
    return name


def _parse_mapping(entries: Iterable[str], *, frontend: bool) -> dict[str, int | None]:
    result: dict[str, int | None] = {}
    kind = "frontend" if frontend else "backend"
    for entry in entries:
        if "=" not in entry:
            raise ValueError(f"{kind} mapping {entry!r} must use name=port")
        name, raw_port = (part.strip() for part in entry.split("=", 1))
        if not name or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError(f"invalid {kind} process/site name: {name!r}")
        if name in result:
            raise ValueError(f"duplicate {kind} mapping name: {name}")
        if raw_port.lower() == "none":
            if frontend:
                raise ValueError(f"frontend {name!r} cannot use none")
            result[name] = None
            continue
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise ValueError(f"invalid {kind} port for {name}: {raw_port!r}") from exc
        if not 1 <= port <= 65535:
            raise ValueError(f"{kind} port for {name} is outside 1..65535: {port}")
        result[name] = port
    return result


def validate_port_contract(
    frontend_entries: Iterable[str],
    backend_entries: Iterable[str],
    *,
    require_frontend: bool = False,
) -> dict[str, dict[str, int | None]]:
    frontend = _parse_mapping(frontend_entries, frontend=True)
    backend = _parse_mapping(backend_entries, frontend=False)
    if require_frontend and not frontend:
        raise ValueError("at least one frontend port mapping is required")
    owners: dict[int, str] = {}
    for kind, mappings in (("frontend", frontend), ("backend", backend)):
        for name, port in mappings.items():
            if port is None:
                continue
            if port in owners:
                raise ValueError(
                    f"duplicate port {port}: {owners[port]} and {kind}:{name}"
                )
            owners[port] = f"{kind}:{name}"
    return {"frontend": frontend, "backend": backend}


def _git_root(root: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise ValueError(f"{root} is not inside a Git repository")
    git_root = Path(result.stdout.strip()).resolve()
    if git_root != root.resolve():
        raise ValueError(
            f"scope must be the Git repository root: requested {root.resolve()}, actual {git_root}"
        )
    return git_root


def _iter_files(root: Path):
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if len(relative.parts) >= 2 and relative.parts[:2] == ("deploy", "runtime"):
            continue
        if path.is_file() and not path.is_symlink():
            yield path, relative


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _package_candidate(root: Path, path: Path, relative: Path) -> dict:
    data = _read_json(path)
    dependencies = set()
    for field in ("dependencies", "devDependencies", "peerDependencies"):
        value = data.get(field, {})
        if isinstance(value, dict):
            dependencies.update(value)
    scripts = data.get("scripts", {}) if isinstance(data.get("scripts"), dict) else {}
    candidate_types = []
    signals = []
    frontend_hits = sorted(dependencies & FRONTEND_PACKAGES)
    backend_hits = sorted(dependencies & BACKEND_PACKAGES)
    if frontend_hits or any("vite" in str(command) for command in scripts.values()):
        candidate_types.append("frontend")
        signals.append(f"frontend packages/scripts: {', '.join(frontend_hits) or 'vite command'}")
    if backend_hits or any(name in scripts for name in ("start", "server")):
        candidate_types.append("node-backend")
        signals.append(f"backend packages/start scripts: {', '.join(backend_hits) or 'start/server'}")
    for name in scripts:
        lowered = name.lower()
        if "worker" in lowered or "consumer" in lowered:
            candidate_types.append("worker")
            signals.append(f"package script: {name}")
        if "schedule" in lowered or "cron" in lowered:
            candidate_types.append("scheduler")
            signals.append(f"package script: {name}")
    if not candidate_types:
        candidate_types.append("node-unknown")
        signals.append("package.json requires manual classification")
    package_name = data.get("name") if isinstance(data.get("name"), str) else None
    return {
        "path": relative.as_posix(),
        "suggestedName": package_name or (path.parent.name if path.parent != root else root.name),
        "candidateTypes": sorted(set(candidate_types)),
        "signals": signals,
        "scripts": {key: str(value) for key, value in sorted(scripts.items())},
        "needsConfirmation": True,
    }


def _discover(root: Path) -> tuple[list[dict], dict[str, list[str]], list[str], list[str]]:
    components: list[dict] = []
    persistent: list[str] = []
    existing_deploy: list[str] = []
    config: dict[str, list[str]] = {
        "environment": [],
        "iisPm2OrService": [],
        "containers": [],
        "ci": [],
    }
    for path, relative in _iter_files(root):
        name = path.name.lower()
        if name == "package.json":
            components.append(_package_candidate(root, path, relative))
        elif name in {"pom.xml", "build.gradle", "build.gradle.kts"}:
            components.append(
                {
                    "path": relative.as_posix(),
                    "suggestedName": path.parent.name if path.parent != root else root.name,
                    "candidateTypes": ["java-backend"],
                    "signals": [name],
                    "needsConfirmation": True,
                }
            )
        elif name in {"pyproject.toml", "requirements.txt", "poetry.lock", "pipfile"}:
            components.append(
                {
                    "path": relative.as_posix(),
                    "suggestedName": path.parent.name if path.parent != root else root.name,
                    "candidateTypes": ["python-unknown"],
                    "signals": [name],
                    "needsConfirmation": True,
                }
            )
        if name.startswith(".env") or name in {"application.yml", "application.yaml", "application.properties"}:
            config["environment"].append(relative.as_posix())
        if name in {"web.config", "ecosystem.config.cjs", "ecosystem.config.js"} or name.endswith((".service", ".ps1", ".bat")):
            config["iisPm2OrService"].append(relative.as_posix())
        if name in {"dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}:
            config["containers"].append(relative.as_posix())
        if ".github" in relative.parts or name in {"azure-pipelines.yml", ".gitlab-ci.yml", "jenkinsfile"}:
            config["ci"].append(relative.as_posix())
        if relative.parts and relative.parts[0].lower() in PERSISTENT_NAMES:
            persistent.append(relative.parts[0])
        if relative.parts and relative.parts[0] == "deploy":
            existing_deploy.append(relative.as_posix())
    return components, config, sorted(set(persistent)), sorted(set(existing_deploy))


def inspect(
    root: Path,
    *,
    frontend_ports: Iterable[str],
    backend_ports: Iterable[str],
    explicit_application_name: str | None = None,
) -> dict:
    root = _git_root(Path(root).resolve())
    application_name = validate_application_name(root.name)
    if explicit_application_name is not None and explicit_application_name != application_name:
        raise ValueError(
            f"explicit applicationName {explicit_application_name!r} does not match repository directory {application_name!r}"
        )
    ports = validate_port_contract(frontend_ports, backend_ports)
    components, config, persistent_candidates, existing_deploy = _discover(root)
    ambiguities = [
        "Confirm that the Git repository contains exactly one application.",
        "Confirm every candidate component, exact entry point, process count, and whether it listens on a port.",
        "Confirm build/test/start commands, runtime versions, CORS/proxy/WebSocket routes, health checks, and writable data paths.",
    ]
    if not ports["frontend"] and any("frontend" in c["candidateTypes"] for c in components):
        ambiguities.append("Frontend candidates exist but no frontend port mapping was supplied.")
    network_backend_candidates = any(
        any(kind in {"node-backend", "java-backend", "python-unknown"} for kind in c["candidateTypes"])
        for c in components
    )
    if network_backend_candidates and not ports["backend"]:
        ambiguities.append("Backend candidates exist but no backend port/none mapping was supplied.")
    return {
        "status": "BLOCKED" if ambiguities else "READY",
        "repositoryRoot": str(root),
        "applicationName": application_name,
        "serverRoot": f"C:/Procurement/Apps/{application_name}",
        "providedPorts": ports,
        "componentCandidates": components,
        "configurationCandidates": config,
        "persistentPathCandidates": persistent_candidates,
        "existingDeploymentFiles": existing_deploy,
        "ambiguities": ambiguities,
        "limitations": [
            "Candidate discovery is advisory and must be confirmed from project evidence.",
            "Server port availability is not checked by this local script.",
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".", type=Path)
    parser.add_argument("--application-name")
    parser.add_argument("--frontend", action="append", default=[], metavar="NAME=PORT")
    parser.add_argument("--backend", action="append", default=[], metavar="NAME=PORT|none")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = inspect(
            args.root,
            frontend_ports=args.frontend,
            backend_ports=args.backend,
            explicit_application_name=args.application_name,
        )
    except ValueError as exc:
        json.dump({"status": "BLOCKED", "errors": [str(exc)]}, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 2
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if report["status"] == "READY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
