# Node adapter

Read this reference when a backend, worker, scheduler, or build runtime uses Node.js.

## Determine the production runtime set

Confirm the package root, lockfile, package manager, original build/start scripts, generated entry point, working directory, production dependencies, static/template files, runtime configuration, and every non-HTTP process. Do not treat a development server as a production entry point.

Copy the build output and all required runtime resources to `deploy/runtime/backend/<processName>`. The package must also provide production dependencies in a form compatible with the target Windows CPU architecture and exact Node ABI. A `node_modules` tree installed on macOS or Linux is not a valid Windows runtime when native modules are present.

Prefer a lockfile-driven production install performed for Windows in a compatible local/CI builder, then package the resulting runtime. Record Node major version, architecture, package-manager version, lockfile hash, and install command. Do not run an unreviewed dependency upgrade.

## PM2 shape

Use a stable generated JavaScript entry path, an explicit `cwd`, and a unique stable PM2 name. Represent workers and schedulers even when they listen on no port. Preserve instance count and execution mode unless the user explicitly approves a change.

PM2 does not make repository `.env.example` values active. Document secure one-time environment configuration and use `pm2 restart <names> --update-env` after an environment change.

## Validation

- Start each process from its generated runtime directory with production settings when the required local Node runtime is available.
- Perform locally feasible HTTP/WebSocket, worker/queue, scheduled-task, signal, and log checks.
- Record compatibility evidence for native modules; require their actual load check later on the target Windows environment.
- Confirm runtime `require`/import paths do not escape into source or developer paths.

If Windows-compatible production dependencies cannot be generated or supported by concrete compatibility evidence, return `BLOCKED`. Do not require local PM2; put PM2 startup, process ownership, target health, and log checks in the server runbook.
