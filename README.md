# Windows IIS + PM2 Deployment Skills

This repository contains a portable [Agent Skills](https://agentskills.io/) skill for adapting an existing single-application repository to a pull-and-run Windows Server deployment without changing its business behavior.

## Included skill

`preserve-and-deploy-windows-app` inventories an unfamiliar frontend/backend repository, establishes a preservation baseline, packages locally built runtime artifacts under `deploy/runtime/`, and generates IIS/PM2 deployment material.

The skill is intentionally conservative:

- The repository name is the application name.
- The user must supply every IIS and backend listening port.
- Business source, dependencies, routes, configuration semantics, and data structures are preserved by default.
- A result is either `READY` or `BLOCKED`; `READY` means the local deployment package is ready to take to the server, not that the server is already deployed.
- Local IIS, PM2, Windows Server, and target-server access are not required. The generated server runbook checks port ownership before an update and never terminates unknown processes automatically.

## Use

Install or expose `skills/preserve-and-deploy-windows-app` to an Agent Skills-compatible client, then invoke it from the application repository with explicit ports:

```text
Use preserve-and-deploy-windows-app for the current repository.
Frontend port: 5186
Backend port: 3015
```

For multiple sites or processes, name every mapping:

```text
Frontend ports: portal=5186, report=5187
Backend ports: api=3015, websocket=3016, worker=none
```

The agent must stop for clarification if ports, process identities, application boundaries, writable-data locations, runtime requirements, or entry points are ambiguous.

## Repository contents

```text
skills/preserve-and-deploy-windows-app/
├── SKILL.md
├── assets/
├── references/
└── scripts/
```

The Python helpers use only the standard library. Windows-only port and process checks are implemented in PowerShell.

## Validation

```bash
python3 -m unittest discover -s tests -v
python3 /path/to/skill-creator/scripts/quick_validate.py skills/preserve-and-deploy-windows-app
```

## License

Apache-2.0. See [LICENSE](LICENSE).
