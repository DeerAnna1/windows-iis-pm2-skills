# Windows Server, IIS, PM2, update, and rollback

Read this reference when generating server instructions and before every deployment or update. During ordinary local skill execution, generate these instructions but do not run IIS, PM2, port-owner, health, or rollback checks. They run later on the target Windows Server and are not prerequisites for local `READY`.

## Fixed layout

For `applicationName`:

- repository: `C:/Procurement/Apps/<applicationName>`
- single frontend site: `C:/Procurement/Apps/<applicationName>/deploy/runtime/frontend`
- multiple frontend sites: stable named children under that frontend directory
- backend: stable named children under `C:/Procurement/Apps/<applicationName>/deploy/runtime/backend`

IIS documentation must state each site name, exact physical path, binding IP/host/port, application pool identity, and API/WebSocket proxy rule. Never document only relative paths.

## One-time prerequisites

Document the exact versions actually required, including Git, target runtime(s), PM2, IIS, Static Content, URL Rewrite, ARR proxy, and WebSocket Protocol when used. Document service-account rights, repository read/execute ACLs, external writable-directory modify ACLs, Git credentials, environment configuration, log location, and backup location. If the local manifest reports `uninitialized`, `git-unborn`, or `parent-git`, publishing the selected project as the approved server repository is a later distribution prerequisite, not a local preparation gate.

Check target ports on the server. Local project validation cannot prove server availability.

## PM2 commands

The root contains the only `ecosystem.config.cjs`. It derives all paths from `__dirname`, uses stable unique process names, and includes every backend, worker, scheduler, and queue consumer.

First start from the repository root:

```powershell
pm2 start ecosystem.config.cjs
pm2 save
```

For an environment-aware restart, name only this application's processes:

```powershell
pm2 restart <processName1> <processName2> --update-env
pm2 save
```

Do not use broad commands such as `pm2 restart all` on a shared server.

## Mandatory update sequence

1. Record current commit, `pm2 jlist`, process PIDs/paths, health result, and artifact checksums.
2. Stop only the target PM2 process names.
3. Run `test_server_ports.ps1` for every backend listening port. If any still listens, report PID and full command line and stop. Never terminate an unknown owner automatically.
4. Copy `deploy/runtime`, `ecosystem.config.cjs`, `deploy/manifest.json`, and checksums to a timestamped backup outside the repository working tree.
5. Pull the intended revision with the repository's approved Git workflow. Do not discard uncommitted server changes silently.
6. Verify every entry in `deploy/checksums.sha256` before starting.
7. Start/restart only the named application processes with `--update-env` where environment values may have changed.
8. For every network process, compare PM2 PID, listening-port PID, full command line, and executable/working path. They must resolve to this repository's runtime.
9. Run health checks, smoke tests, WebSocket checks, worker/scheduler checks, and inspect fresh error logs.

## Rollback

On any failed verification:

1. Stop the named new PM2 processes.
2. Re-check ports and stop if an unknown process owns one.
3. Restore the backed-up runtime and `ecosystem.config.cjs`.
4. Restore secure environment configuration only from its separate approved backup when it changed.
5. Start the prior PM2 configuration, verify PID/port/path ownership, health, smoke tests, and logs.
6. Record the failed commit, restored commit/artifact manifest, reason, and evidence.

Rollback commands must use the deployment's concrete backup path and process names; placeholders are acceptable only in the generated template before the deployment plan is confirmed.
