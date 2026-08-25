"""Render IIS, PM2, environment, manifest-facing paths, and deployment documents."""

from __future__ import annotations

import json
import os
import platform
import re
from html import escape
from pathlib import Path

from runtime_plan import is_placeholder, safe_relative


ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def render_web_config(site: dict, process_by_name: dict[str, dict]) -> str:
    template = (ASSETS_DIR / "web.config.template").read_text(encoding="utf-8")
    rules: list[str] = []
    websocket_enabled = any(proxy["websocket"] for proxy in site.get("proxies", []))
    for index, proxy in enumerate(site.get("proxies", []), start=1):
        prefix = proxy["pathPrefix"].strip("/")
        match = re.escape(prefix) + r"(?:/(.*))?" if prefix else r"(.*)"
        target_port = process_by_name[proxy["targetProcess"]]["port"]
        rule_name = escape(f"proxy-{index}-{proxy['name']}", quote=True)
        rules.extend(
            [
                f'        <rule name="{rule_name}" stopProcessing="true">',
                f'          <match url="^{escape(match, quote=True)}$" />',
                f'          <action type="Rewrite" url="http://127.0.0.1:{target_port}/{{R:0}}" appendQueryString="true" />',
                "        </rule>",
            ]
        )
    spa_rule = ""
    if site["spa"]:
        spa_rule = "\n".join(
            [
                '        <rule name="spa-fallback" stopProcessing="true">',
                '          <match url=".*" />',
                '          <conditions logicalGrouping="MatchAll">',
                '            <add input="{REQUEST_FILENAME}" matchType="IsFile" negate="true" />',
                '            <add input="{REQUEST_FILENAME}" matchType="IsDirectory" negate="true" />',
                "          </conditions>",
                '          <action type="Rewrite" url="/index.html" />',
                "        </rule>",
            ]
        )
    return (
        template.replace("{{WEBSOCKET_ENABLED}}", "true" if websocket_enabled else "false")
        .replace("{{PROXY_RULES}}", "\n".join(rules))
        .replace("{{SPA_FALLBACK_RULE}}", spa_rule)
    )


def _js(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _path_expression(parts: list[str]) -> str:
    return "path.join(__dirname, " + ", ".join(_js(part) for part in parts) + ")"


def render_ecosystem(processes: list[dict]) -> str:
    template = (ASSETS_DIR / "ecosystem.config.cjs.template").read_text(encoding="utf-8")
    app_blocks: list[str] = []
    for process in processes:
        runtime_parts = ["deploy", "runtime", "backend", process["name"]]
        script_parts = runtime_parts + list(safe_relative(process["script"], "script").parts)
        env = {
            key: value
            for key, value in process.get("environmentExample", {}).items()
            if not is_placeholder(value)
        }
        lines = [
            "    {",
            f"      name: {_js(process['name'])},",
            f"      cwd: {_path_expression(runtime_parts)},",
        ]
        if process["kind"] == "java":
            arguments = [_js(value) for value in process.get("jvmArgs", [])]
            arguments.extend([_js("-jar"), _path_expression(script_parts)])
            arguments.extend(_js(value) for value in process.get("args", []))
            lines.extend(
                [
                    f"      script: {_js(process.get('interpreter') or 'java')},",
                    "      interpreter: \"none\",",
                    f"      args: [{', '.join(arguments)}],",
                ]
            )
        else:
            default_interpreter = "python" if process["kind"] == "python" else "node"
            lines.extend(
                [
                    f"      script: {_path_expression(script_parts)},",
                    f"      interpreter: {_js(process.get('interpreter') or default_interpreter)},",
                    f"      args: {json.dumps(process.get('args', []), ensure_ascii=False)},",
                ]
            )
        if env:
            lines.append(f"      env: {json.dumps(env, ensure_ascii=False, sort_keys=True)},")
        lines.extend(["      autorestart: true,", "    }"])
        app_blocks.append("\n".join(lines))
    return template.replace("{{PM2_APPS}}", ",\n".join(app_blocks))


def write_environment_examples(stage_deploy: Path, processes: list[dict]) -> None:
    env_dir = stage_deploy / "env"
    env_dir.mkdir(parents=True, exist_ok=True)
    for process in processes:
        values = process.get("environmentExample", {})
        content = "".join(f"{key}={values[key]}\n" for key in sorted(values))
        (env_dir / f"{process['name']}.env.example").write_text(content, encoding="utf-8")


def runtime_records(application_name: str, frontends: list[dict], processes: list[dict]):
    server_root = f"C:/Procurement/Apps/{application_name}"
    multiple_frontends = len(frontends) > 1
    frontend_records = []
    for site in frontends:
        relative = f"deploy/runtime/frontend/{site['name']}" if multiple_frontends else "deploy/runtime/frontend"
        frontend_records.append(
            {
                "name": site["name"],
                "port": site["port"],
                "bindingIp": site.get("bindingIp", "*"),
                "hostName": site.get("hostName", ""),
                "runtimePath": f"{server_root}/{relative}",
                "spa": site["spa"],
                "proxies": site.get("proxies", []),
            }
        )
    process_records = []
    for process in processes:
        relative = f"deploy/runtime/backend/{process['name']}"
        process_records.append(
            {
                "name": process["name"],
                "kind": process["kind"],
                "port": process["port"],
                "listens": process["listens"],
                "runtimePath": f"{server_root}/{relative}",
                "script": process["script"],
                "interpreter": process.get("interpreter"),
                "args": process.get("args", []),
                "jvmArgs": process.get("jvmArgs", []),
                "portBinding": process.get("portBinding"),
            }
        )
    return frontend_records, process_records


def write_docs(stage_deploy: Path, plan: dict, frontends: list[dict], processes: list[dict]) -> None:
    application = plan["applicationName"]
    server_root = f"C:/Procurement/Apps/{application}"
    process_names = " ".join(process["name"] for process in processes)
    runtime_lines = [f"- `{key}`: `{value}`" for key, value in sorted(plan["target"]["runtimes"].items())]
    persistent_lines = [
        f"- `{item['name']}`: `{item['serverPath']}` — {item['purpose']}"
        for item in plan.get("persistentDirectories", [])
    ] or ["- None confirmed. Re-check writable paths before deployment."]
    prerequisites = f"""# Server prerequisites

Application repository: `{server_root}`

## Required target

- OS: `{plan['target']['os']}`
- Architecture: `{plan['target']['architecture']}`
{os.linesep.join(runtime_lines)}
- IIS Static Content and URL Rewrite; install ARR proxy when proxies are listed.
- IIS WebSocket Protocol when any generated proxy is marked WebSocket.
- Git access, PM2 startup persistence, service-account read/execute access to the repository, and modify access only to external writable directories.
- If `manifest.json` reports `uninitialized`, `git-unborn`, or `parent-git`, first publish this selected project directory as the approved server repository; this is a distribution step, not a local packaging gate.

## Secure one-time configuration

Use `deploy/env/*.env.example` as a name/value contract. Store actual secrets in the approved protected server configuration; do not commit them. PM2 does not load the example files automatically.

## Persistent directories outside Git Pull scope

{os.linesep.join(persistent_lines)}
"""
    iis_sections = []
    for site in frontends:
        proxy_lines = []
        for proxy in site["proxies"]:
            target = next(item for item in processes if item["name"] == proxy["targetProcess"])
            proxy_lines.append(
                f"- `{proxy['pathPrefix']}` -> `http://127.0.0.1:{target['port']}`; WebSocket: `{str(proxy['websocket']).lower()}`"
            )
        iis_sections.append(
            f"""## {site['name']}

- Physical path: `{site['runtimePath']}`
- Binding IP: `{site['bindingIp']}`
- Port: `{site['port']}`
- Host name: `{site['hostName'] or '(none)'}`
- SPA fallback: `{str(site['spa']).lower()}`
- Proxies:
{os.linesep.join(proxy_lines) if proxy_lines else '- None'}
"""
        )
    iis = "# IIS setup\n\n" + ("\n".join(iis_sections) or "No frontend sites are defined.\n")
    if process_names:
        first_start = "pm2 start ecosystem.config.cjs\npm2 save"
        update_command = f"pm2 restart {process_names} --update-env\npm2 save"
    else:
        first_start = "No backend PM2 processes are defined."
        update_command = "No backend PM2 processes are defined."
    update = f"""# Update and rollback

Repository: `{server_root}`

## First start

```powershell
Set-Location '{server_root}'
{first_start}
```

## Mandatory update gate

1. Record the current Git commit, checksums, PM2 PIDs, executable paths, and health result.
2. Stop only these processes: `{process_names or '(no backend processes)'}`.
3. Run `.\\deploy\\test_server_ports.ps1 -Mode BeforeUpdate -ManifestPath .\\deploy\\manifest.json`. If a target port remains owned, report its PID and full command line and stop; do not terminate an unknown process.
4. Back up `deploy/runtime`, `ecosystem.config.cjs`, manifest, and checksums to a timestamped directory outside `{server_root}`.
5. Confirm the approved remote and branch, then pull without discarding server worktree changes:

```powershell
git status --short
git pull --ff-only
```

6. Verify every SHA256 in `deploy/checksums.sha256`.
7. Update command:

```powershell
{update_command}
```

8. Run `.\\deploy\\test_server_ports.ps1 -Mode AfterStart -ManifestPath .\\deploy\\manifest.json`, then match PM2 PID, listening-port PID, full command line, and actual path to this repository.
9. Run health, smoke, WebSocket, worker/scheduler, and fresh-log checks.

## Rollback

On any failed verification, stop only the named processes, restore the timestamped runtime and `ecosystem.config.cjs` backup, start the previous configuration, verify PID/port/path ownership, rerun health and smoke checks, and record the failed and restored revisions. Never overwrite external persistent-data directories during rollback.
"""
    validation_lines = [f"- `{key}`: `{value}`" for key, value in sorted(plan.get("validation", {}).items())]
    excluded_lines = [
        f"- `{item['name']}`: {item['reason']} (user confirmed: `{str(item['userConfirmed']).lower()}`)"
        for item in plan.get("excludedProcesses", [])
    ]
    build_validation = plan.get("build", {}).get("validation", {})
    build_lines = [f"- `{key}`: `{value}`" for key, value in sorted(build_validation.items())]
    release = f"""# Release report

Packaging status: `PREPARED` (the agent may report local preparation `READY` after every local preservation, packaging, and feasible runtime gate passes; target-server checks remain pending).

- Application: `{application}`
- Server root: `{server_root}`
- Build commands: {json.dumps(plan['build']['commands'], ensure_ascii=False)}
- Build host: `{platform.system()} {platform.machine()}`
- Target: `{plan['target']['os']} {plan['target']['architecture']}`

## Build baseline/regression results

{os.linesep.join(build_lines) if build_lines else '- No results supplied; final status must be BLOCKED.'}

## Local preparation validation results

{os.linesep.join(validation_lines) if validation_lines else '- No results supplied; final status must be BLOCKED.'}

## Explicitly excluded processes

{os.linesep.join(excluded_lines) if excluded_lines else '- None.'}

## Rollback path

Use the timestamped external backup defined in `UPDATE-AND-ROLLBACK.md`; the concrete path must be recorded during deployment.
"""
    documents = {
        "SERVER-PREREQUISITES.md": prerequisites,
        "IIS-SETUP.md": iis,
        "UPDATE-AND-ROLLBACK.md": update,
        "RELEASE-REPORT.md": release,
    }
    for name, content in documents.items():
        (stage_deploy / name).write_text(content.replace("\r\n", "\n"), encoding="utf-8")
