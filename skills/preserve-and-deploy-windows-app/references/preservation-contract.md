# Preservation contract and release gates

Read this reference before approving any deployment plan and again before reporting local preparation complete.

## Existing behavior is the contract

The deployment layer may package and configure existing behavior; it does not authorize redesign. By default, only `deploy/**`, root `ecosystem.config.cjs`, and `.gitignore` may change. Any source change requires a demonstrated deployment necessity, advance disclosure, minimal scope, and complete regression verification.

Preserve:

- all business modules, routes, authentication and authorization behavior;
- environment-variable names and meaning;
- startup working directories and arguments;
- schemas, file formats, database behavior, queues, schedules, and process counts;
- static assets, templates, native libraries, external configuration, and runtime-support files.

Do not infer that an unused-looking module is disposable. Do not replace a process with another process merely because their names or frameworks look similar.

## Baseline evidence

Record before changes:

- Git commit, branch, and clean/dirty state when available, otherwise `uninitialized`;
- relevant file snapshot and hashes;
- original build, test, package, and feasible startup commands;
- each command's exit status and material output;
- unavailable checks and the exact missing condition;
- runtime and package-manager versions.

After packaging, repeat the same locally feasible commands. An existing failure may remain documented, but a new failure is a blocker. A local check that was never run is not a pass. Target-server-only checks are recorded as deferred deployment checks, not failed local checks.

## Writable and persistent data

Identify uploads, logs, caches, SQLite/database files, generated reports, queue data, user configuration, and temporary working state. Their server locations must not be replaced by an update or deployment artifact restoration. Document the external path, ownership/ACL, backup policy, and environment variable or configuration that points to it.

If the current application writes into its source tree and the location cannot be redirected without changing behavior, return `BLOCKED` and ask for an explicit persistence design.

## Artifact evidence

For every artifact, record source path, deployed relative path, size, and SHA256. The manifest must also record application name, version-control state, optional Git commit/dirty metadata, build time in UTC, build commands, build host OS/architecture, target Windows architecture, runtime requirements, ports, process inventory, IIS sites, and validation results.

Secrets are never artifact evidence. Detect likely credentials, but treat pattern scanning as a supplement to configuration review rather than proof that no secret exists.

## Status decision

Return `READY` only if:

- the selected project directory is one confirmed application;
- all ports are supplied, unique, and consistently configured;
- all processes and sites are accounted for;
- all required runtime artifacts were locally built, copied, and checksummed; if Git exists, they are not ignored;
- locally feasible generated working-directory startup checks pass, and target-only checks are documented precisely;
- preservation comparison and regression checks introduce no failure;
- Windows/architecture compatibility is proven for native dependencies;
- IIS/PM2/update/rollback documentation is complete;
- no required local preparation check remains ambiguous or unavailable.

Otherwise return `BLOCKED` with the precise missing input or failed gate. There is no partial-success state.

`READY` means ready for server deployment, not deployed or production-verified. Local absence of IIS, PM2, Windows Server, or target-server access is expected. Generate the server prerequisites, port-owner checks, IIS/PM2 startup checks, health/smoke checks, and rollback procedure; do not require their execution to declare local preparation `READY`.

Git initialization, a first commit, a remote repository, and push credentials are distribution prerequisites only when the selected server update workflow uses Git Pull. Record missing Git steps, but do not treat them as local packaging failures.
