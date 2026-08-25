"""Validation boundary for reviewed runtime packaging plans."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any


SENSITIVE_KEY = re.compile(
    r"(?:password|passwd|pwd|secret|token|api[_-]?key|private[_-]?key|connection[_-]?string)",
    re.IGNORECASE,
)
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def load_plan(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read plan JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("plan must be a JSON object")
    return value


def is_placeholder(value: str) -> bool:
    stripped = value.strip()
    return (
        not stripped
        or (stripped.startswith("<") and stripped.endswith(">"))
        or (stripped.startswith("${") and stripped.endswith("}"))
    )


def safe_relative(value: Any, owner: str) -> PurePosixPath:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{owner} must be a non-empty relative path")
    normalized = value.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError(f"{owner} must stay inside the project directory: {value!r}")
    return path


def safe_source(root: Path, value: Any, owner: str) -> Path:
    relative = safe_relative(value, owner)
    path = root.joinpath(*relative.parts)
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError(f"{owner} does not exist: {relative.as_posix()}") from exc
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"{owner} escapes the project directory: {relative.as_posix()}") from exc
    if relative.parts and relative.parts[0] == "deploy":
        raise ValueError(f"{owner} must be an original local build output, not deploy/**")
    candidates = [path] if path.is_symlink() else []
    if path.is_dir():
        candidates.extend(item for item in path.rglob("*") if item.is_symlink())
    if candidates:
        raise ValueError(f"{owner} contains symlinks and cannot be packaged safely: {candidates[0]}")
    return path


def git_source(root: Path) -> dict[str, Any]:
    unavailable = {
        "versionControl": "uninitialized",
        "commit": None,
        "dirty": None,
        "worktreeStatus": [],
    }
    try:
        top = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return unavailable
    if top.returncode != 0:
        return unavailable
    commit = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        check=False,
        capture_output=True,
        text=True,
    )
    status = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain"],
        check=False,
        capture_output=True,
        text=True,
    )
    exact_root = Path(top.stdout.strip()).resolve() == root.resolve()
    if not exact_root:
        return {
            "versionControl": "parent-git",
            "commit": None,
            "dirty": None,
            "worktreeStatus": [],
        }
    version_control = "git"
    if commit.returncode != 0:
        version_control = "git-unborn"
    return {
        "versionControl": version_control,
        "commit": commit.stdout.strip() if commit.returncode == 0 else None,
        "dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
        "worktreeStatus": status.stdout.splitlines() if status.returncode == 0 else [],
    }


def _require_list(plan: dict, key: str) -> list:
    value = plan.get(key)
    if not isinstance(value, list):
        raise ValueError(f"plan.{key} must be an array")
    return value


def _valid_port(value: Any, owner: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ValueError(f"{owner} port must be an integer in 1..65535")
    return value


def _validate_name(value: Any, owner: str) -> str:
    if not isinstance(value, str) or not SAFE_NAME.fullmatch(value):
        raise ValueError(f"{owner} name must match {SAFE_NAME.pattern}: {value!r}")
    if value.endswith((".", " ")) or value.split(".", 1)[0].upper() in WINDOWS_RESERVED:
        raise ValueError(f"{owner} name is not a usable Windows directory name: {value!r}")
    return value


def validate_plan(root: Path, plan: dict[str, Any]) -> dict[str, Any]:
    application_name = plan.get("applicationName")
    if application_name != root.name:
        raise ValueError(
            f"plan applicationName {application_name!r} must match project directory {root.name!r}"
        )
    _validate_name(application_name, "application")
    target = plan.get("target")
    build = plan.get("build")
    if not isinstance(target, dict) or not isinstance(target.get("runtimes"), dict):
        raise ValueError("plan.target must include os, architecture, and runtimes")
    if not target.get("os") or not target.get("architecture"):
        raise ValueError("plan.target.os and plan.target.architecture are required")
    if "windows" not in str(target["os"]).lower():
        raise ValueError("plan.target.os must identify the target Windows Server version")
    if not isinstance(build, dict) or not isinstance(build.get("commands"), list):
        raise ValueError("plan.build.commands must be an array of original build commands")

    frontends = _require_list(plan, "frontends")
    processes = _require_list(plan, "processes")
    if not frontends and not processes:
        raise ValueError("plan must contain at least one frontend or process")
    ports: dict[int, str] = {}
    names: set[str] = set()
    process_by_name: dict[str, dict] = {}

    for site in frontends:
        if not isinstance(site, dict):
            raise ValueError("each frontend must be an object")
        name = _validate_name(site.get("name"), "frontend")
        if name in names:
            raise ValueError(f"duplicate component name: {name}")
        names.add(name)
        port = _valid_port(site.get("port"), f"frontend {name}")
        if port in ports:
            raise ValueError(f"duplicate port {port}: {ports[port]} and frontend:{name}")
        ports[port] = f"frontend:{name}"
        source = safe_source(root, site.get("source"), f"frontend {name} source")
        if not source.is_dir():
            raise ValueError(f"frontend {name} source must be a directory")
        if not (source / "index.html").is_file():
            raise ValueError(f"frontend {name} source does not contain index.html")
        if not isinstance(site.get("spa"), bool):
            raise ValueError(f"frontend {name}.spa must be true or false")
        if not isinstance(site.get("proxies", []), list):
            raise ValueError(f"frontend {name}.proxies must be an array")

    for process in processes:
        if not isinstance(process, dict):
            raise ValueError("each process must be an object")
        name = _validate_name(process.get("name"), "process")
        if name in names:
            raise ValueError(f"duplicate component name: {name}")
        names.add(name)
        process_by_name[name] = process
        listens = process.get("listens")
        if not isinstance(listens, bool):
            raise ValueError(f"process {name}.listens must be true or false")
        port = process.get("port")
        if listens:
            port = _valid_port(port, f"process {name}")
            if port in ports:
                raise ValueError(f"duplicate port {port}: {ports[port]} and backend:{name}")
            ports[port] = f"backend:{name}"
        elif port is not None:
            raise ValueError(f"non-listening process {name} must use port null/none")
        kind = process.get("kind")
        if kind not in {"node", "java", "python", "worker", "scheduler", "other"}:
            raise ValueError(f"unsupported process kind for {name}: {kind!r}")
        source = safe_source(root, process.get("source"), f"process {name} source")
        script = safe_relative(process.get("script"), f"process {name} script")
        artifact_name = process.get("artifactName")
        if source.is_file():
            deployed_name = artifact_name or source.name
            _validate_name(deployed_name, f"process {name} artifact")
            if script.as_posix() != deployed_name:
                raise ValueError(
                    f"process {name} script must equal the packaged file name {deployed_name!r}"
                )
        elif not source.joinpath(*script.parts).is_file():
            raise ValueError(f"process {name} script is missing from source: {script.as_posix()}")
        args = process.get("args", [])
        if not isinstance(args, list) or not all(isinstance(value, str) for value in args):
            raise ValueError(f"process {name}.args must be an array of strings")
        jvm_args = process.get("jvmArgs", [])
        if not isinstance(jvm_args, list) or not all(isinstance(value, str) for value in jvm_args):
            raise ValueError(f"process {name}.jvmArgs must be an array of strings")
        environment = process.get("environmentExample", {})
        if not isinstance(environment, dict):
            raise ValueError(f"process {name}.environmentExample must be an object")
        for key, value in environment.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError(f"process {name} environment names and values must be strings")
            if not ENV_NAME.fullmatch(key):
                raise ValueError(f"process {name} has invalid environment variable name: {key!r}")
            if any(character in value for character in ("\r", "\n", "\x00")):
                raise ValueError(f"process {name}.{key} environment example must be one line")
            if SENSITIVE_KEY.search(key) and not is_placeholder(value):
                raise ValueError(
                    f"sensitive environment value {name}.{key} must be a placeholder, not a real secret"
                )
        if listens:
            binding = process.get("portBinding")
            if not isinstance(binding, dict) or binding.get("type") not in {"env", "arg", "file"}:
                raise ValueError(
                    f"listening process {name}.portBinding must explicitly use env, arg, or file"
                )
            binding_type = binding["type"]
            if binding_type == "env":
                variable = binding.get("name")
                if not isinstance(variable, str) or environment.get(variable) != str(port):
                    raise ValueError(
                        f"process {name} environment port binding must map one named variable to {port}"
                    )
            elif binding_type == "arg":
                argument = binding.get("value")
                if not isinstance(argument, str) or argument not in args or str(port) not in argument:
                    raise ValueError(
                        f"process {name} argument port binding must name an exact argument containing {port}"
                    )
            else:
                if source.is_file():
                    raise ValueError(
                        f"process {name} file port binding requires a directory source so the config is packaged"
                    )
                binding_path = safe_relative(binding.get("path"), f"process {name} portBinding.path")
                binding_file = source.joinpath(*binding_path.parts)
                if not binding_file.is_file():
                    raise ValueError(f"process {name} port binding file does not exist: {binding_path}")
                try:
                    binding_text = binding_file.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    raise ValueError(f"process {name} port binding file must be UTF-8 text") from exc
                if str(port) not in binding_text:
                    raise ValueError(
                        f"process {name} port binding file does not contain confirmed port {port}"
                    )

    for site in frontends:
        for proxy in site.get("proxies", []):
            if not isinstance(proxy, dict):
                raise ValueError(f"frontend {site['name']} proxy must be an object")
            _validate_name(proxy.get("name"), f"frontend {site['name']} proxy")
            prefix = proxy.get("pathPrefix")
            if not isinstance(prefix, str) or not re.fullmatch(r"/[A-Za-z0-9._~!$&'()*+,;=:@/-]*", prefix):
                raise ValueError(f"frontend {site['name']} proxy pathPrefix must be an explicit URL path")
            target_name = proxy.get("targetProcess")
            target_process = process_by_name.get(target_name)
            if target_process is None or not target_process.get("listens"):
                raise ValueError(
                    f"frontend {site['name']} proxy target {target_name!r} is not a listening process"
                )
            if not isinstance(proxy.get("websocket"), bool):
                raise ValueError(f"frontend {site['name']} proxy websocket must be true or false")

    persistent = plan.get("persistentDirectories", [])
    if not isinstance(persistent, list):
        raise ValueError("plan.persistentDirectories must be an array")
    server_root = f"C:/Procurement/Apps/{application_name}"
    for item in persistent:
        if not isinstance(item, dict) or not all(item.get(key) for key in ("name", "serverPath", "purpose")):
            raise ValueError("each persistent directory requires name, serverPath, and purpose")
        path = str(item["serverPath"]).replace("\\", "/")
        if path == server_root or path.startswith(server_root + "/"):
            raise ValueError(
                f"persistent directory {item['name']} must be outside the Git Pull repository path"
            )
    excluded = plan.get("excludedProcesses")
    if not isinstance(excluded, list):
        raise ValueError("plan.excludedProcesses must be an array, even when empty")
    for item in excluded:
        if not isinstance(item, dict):
            raise ValueError("each excluded process must be an object")
        name = _validate_name(item.get("name"), "excluded process")
        if name in names:
            raise ValueError(f"excluded process {name} is already included as a site or PM2 process")
        names.add(name)
        if not isinstance(item.get("reason"), str) or not item["reason"].strip():
            raise ValueError(f"excluded process {name} requires a reason")
        if item.get("userConfirmed") is not True:
            raise ValueError(f"excluded process {name}.userConfirmed must be true")
    if not isinstance(plan.get("validation", {}), dict):
        raise ValueError("plan.validation must be an object")
    return {
        "frontends": frontends,
        "processes": processes,
        "processByName": process_by_name,
        "excludedProcesses": excluded,
    }
