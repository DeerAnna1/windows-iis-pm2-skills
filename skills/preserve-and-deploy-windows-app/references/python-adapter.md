# Python adapter

Read this reference when a backend, worker, scheduler, or helper runs with Python.

## Package for offline Windows installation

Confirm the interpreter version, virtual-environment expectations, lock/requirements source, entry module or script, working directory, arguments, external files, and all HTTP and non-HTTP processes.

Prefer a Windows-compatible offline wheelhouse plus a pinned requirements file and deterministic launcher. Generate wheels for the target Python version and CPU architecture. Wheels or virtual environments produced on macOS/Linux do not prove Windows compatibility, especially for native extensions.

Copy application runtime files to `deploy/runtime/backend/<processName>` without moving source outputs. Keep the wheelhouse in a stable documented runtime location. Do not commit a real virtual environment or secrets.

## PM2 shape

Use the server virtual environment's `python.exe` or an explicitly documented interpreter and a stable script/module path derived from `__dirname`. Preserve ASGI/WSGI server, worker count, threads, arguments, and working directory.

## Validation

- Build/install from the wheelhouse on a clean Windows-compatible environment with network access disabled.
- Start every process from the generated runtime directory.
- Verify import completeness, health endpoints, workers/schedulers, writable paths, logs, and graceful stop.
- Record Python version, architecture, packaging command, and hashes.

If any required dependency lacks a compatible wheel and no reviewed offline installation path exists, return `BLOCKED`.
