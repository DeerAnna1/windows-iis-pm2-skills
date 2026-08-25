---
name: preserve-and-deploy-windows-app
description: Locally prepare unfamiliar or irregular applications for later Windows Server deployment with IIS and PM2 while preserving existing behavior. Use when inspecting, packaging, or adapting frontend and Node, Java, Python, or mixed-stack applications into pull-and-run deployment material.
license: Apache-2.0
---

# Preserve and Deploy a Windows App

Adapt one existing project directory into one Windows Server application and place locally built runtime artifacts under `deploy/runtime/`. Preserve current behavior first; prefer an additive deployment layer over source changes. Run this skill in the user's local project workspace. Git, local IIS, PM2, Windows Server, and target-server access are not local prerequisites. Git is needed only later if the chosen server update workflow uses Git Pull.

## Non-negotiable gates

- Treat the selected project directory name as `applicationName`. If the user supplies a name, it must equal the intended server application directory.
- The server root is `C:/Procurement/Apps/<applicationName>`. Never rename source directories to satisfy deployment naming.
- Confirm the selected project directory contains one application. Multiple modules are allowed only when they are parts of that application. If it contains independent applications, return `BLOCKED` and request a narrower directory or split.
- Require the user to provide a unique port for every IIS site and every network-listening backend. Require `none` for non-listening workers and schedulers. Never allocate, renumber, or infer ports.
- Reject missing, ambiguous, out-of-range, or duplicate ports before changing files. Only project-configuration conflicts can be checked locally; require the server-side port check before deployment.
- Do not delete, move, rename, or rewrite business source by default. Do not upgrade frameworks, dependencies, databases, or runtimes, and do not change routes, authentication, environment-variable meaning, startup arguments, or data structures.
- Never put secrets in the repository. Generate only `.env.example` files and one-time server configuration instructions.
- Keep writable uploads, logs, caches, databases, and queues outside paths replaced by Git Pull or runtime packaging.
- Return only `READY` or `BLOCKED`. `READY` means the local artifacts and deployment material are ready to take to the server; it does not claim that the server has been deployed. Missing IIS, PM2, Windows Server access, server port checks, or server health results do not by themselves cause `BLOCKED`.

## Phase 1: read-only reconnaissance

Do not modify the project during this phase.

1. Select the project root and establish `applicationName`. Validate it as a Windows directory name; ask rather than silently sanitizing an unsafe or unclear name. Detect Git metadata when available, but do not require Git.
2. Inventory every frontend, HTTP API, WebSocket server, worker, scheduler, queue consumer, and helper process. Record exact entry points, working directories, arguments, runtime versions, build/test/start/package commands, and process counts.
3. Inventory frontend entry points, build tools, output directories, route mode, static assets, templates, native libraries, proxies, CORS, WebSocket paths, health checks, environment variables, external configuration, and writable or persistent data.
4. Inspect existing IIS, PM2, container, service, CI, and deployment configuration. Treat discoveries as candidates until confirmed by project evidence or the user.
5. Run `python scripts/inspect_project.py --frontend <site>=<port> --backend <process>=<port|none>` for a machine-readable candidate inventory and port-contract validation. Repeat each mapping option as needed. The script is advisory: resolve all `ambiguities` before proceeding.

Stop and ask for clarification when an entry point, artifact, application boundary, persistent-data location, or port mapping cannot be proven.

## Phase 2: preservation baseline

Before deployment changes:

1. Record Git commit and worktree state when available; otherwise record version control as `uninitialized`.
2. Run the project's existing build, test, package, and feasible startup checks. Record pass, fail, and unavailable separately; existing failures are baseline facts, not deployment regressions.
3. Capture a source snapshot outside the project with `python scripts/verify_preservation.py capture --root . --snapshot <external-path>`.
4. Record runtime versions and target Windows CPU architecture.

## Phase 3: present and confirm the plan

Before modifying files, show the user:

- `applicationName` and `C:/Procurement/Apps/<applicationName>`;
- every frontend/backend/worker process and the exact user-supplied port or `none`;
- each IIS site's binding, physical path, SPA behavior, and API/WebSocket proxy relationship;
- every PM2 process, entry point, working directory, argument, and runtime;
- local build artifacts, server prerequisites, required environment variables, and persistent directories;
- baseline failures and validation limits.

Wait for confirmation. A port or material scope change requires a revised confirmation.

## Phase 4: add the deployment layer

Modify only `deploy/**`, root `ecosystem.config.cjs`, and `.gitignore` by default. Explain any unavoidable business-source edit first, keep it minimal, and run the full regression suite afterward.

Read only the applicable adapters before preparing artifacts:

- Frontend or IIS work: [references/frontend-adapters.md](references/frontend-adapters.md)
- Java: [references/java-adapter.md](references/java-adapter.md)
- Node: [references/node-adapter.md](references/node-adapter.md)
- Python: [references/python-adapter.md](references/python-adapter.md)
- Windows, IIS, PM2, update, and rollback: [references/windows-iis-pm2.md](references/windows-iis-pm2.md)
- Preservation rules and final gates: [references/preservation-contract.md](references/preservation-contract.md)

Use the original build commands locally. Copy, never move, complete outputs into:

- `deploy/runtime/frontend` for one site, or stable named children for multiple sites;
- `deploy/runtime/backend/<processName>` for backend processes and workers.

Read [references/runtime-plan.md](references/runtime-plan.md), then run `python scripts/prepare_runtime.py --root . --plan <reviewed-plan.json>`. Use `--replace` only after reviewing existing generated deployment targets. The script copies artifacts, creates `manifest.json`, generates `checksums.sha256`, renders `web.config`, creates one root `ecosystem.config.cjs`, writes the four deployment documents, and blocks unsafe release residue. Do not package real `.env` files.

Keep original `dist/`, `target/`, and similar output ignored if the project already does so. When the project is already under Git, ensure `.gitignore` does not ignore `deploy/runtime/`. Do not create or require a Git repository merely to finish local preparation.

## Phase 5: local deployment-preparation verification

Verify all of the following:

1. Existing tests and builds have no new failures.
2. `python scripts/verify_preservation.py verify --root . --snapshot <external-path>` reports no unauthorized source deletion, move, rename, or modification.
3. Run every startup check that is feasible with the local runtimes from the generated runtime working directory. For target-only artifacts or native dependencies, record concrete Windows/architecture compatibility evidence and the exact server-side startup check still required; absence of IIS or PM2 locally is not a failure.
4. Every discovered process is represented in the generated PM2 configuration or is explicitly excluded by the user.
5. Frontend entry, assets, SPA fallback, API/WebSocket proxy, CORS, frontend production configuration, generated IIS configuration, and generated PM2 configuration all use the confirmed mapping.
6. The package contains no developer absolute path, production `localhost` endpoint, real secret, or writable data directory that deployment replacement can overwrite.
7. `manifest.json` records version-control state, optional Git commit/worktree metadata, build commands, runtime versions, target architecture, UTC build time, artifacts, and SHA256 values.
8. If Git is already initialized, confirm `deploy/runtime/**` is not ignored. If Git is absent, report the later initialization/publish steps separately; the absence of Git, staging permission, a commit, or a remote does not block local `READY`.

If a required runtime artifact cannot be produced, copied, or shown compatible with the target Windows architecture, return `BLOCKED`. Do not require IIS or PM2 to be installed locally. Put target-only startup, port-owner, IIS proxy, health, and rollback checks into the generated server instructions.

## Generate the server-side deployment gate

Generate instructions that require the operator to follow [references/windows-iis-pm2.md](references/windows-iis-pm2.md) on the target server. Do not execute these steps locally and do not require their results before reporting local preparation as `READY`:

1. Stop only the named target PM2 processes.
2. Run `scripts/test_server_ports.ps1` and stop if a target port is still listening. Report PID and full command line; never kill an unknown process automatically.
3. Back up runtime artifacts and the PM2 configuration.
4. Pull, verify SHA256, start the named PM2 processes with `--update-env`, then verify PID, port owner, and actual executable path.
5. Run health, smoke, and log checks. Restore the backup and prior PM2 configuration on failure.

## Required final response

State `READY` when every local preparation gate passes; otherwise state `BLOCKED`. Clearly say that IIS/PM2 installation, server port ownership, target startup, health, smoke, and rollback verification remain for the server operator. Include:

- application name and all identified processes;
- complete frontend/backend port mapping;
- full IIS physical path for each site;
- PM2 first-start and update commands;
- locally generated artifacts and their Git readiness (`git`, `git-unborn`, `parent-git`, or `uninitialized`);
- one-time server prerequisites;
- verification results, blockers, and rollback path.
