# Frontend and IIS adapters

Read this reference when the application contains one or more browser frontends.

## Inventory

Confirm each site's source root, package manifest, original production build command, output directory, public/base path, router mode, API base URL, WebSocket URL, environment injection method, and static/template directories. A manifest or framework dependency is a candidate signal, not proof of a deployable site.

Require a user-provided IIS port for every site. For multiple sites, use stable names and separate physical directories under `deploy/runtime/frontend/<siteName>`. For one site, use `deploy/runtime/frontend` directly.

## Package the original output

Run the project's production build command and copy the complete output without filtering. Confirm `index.html` and every referenced asset exist after copying. Do not reconstruct a frontend from source files and do not rewrite bundles to change endpoint values.

Production API/WebSocket configuration must use the confirmed mapping. If values are compiled into the bundle, use the existing documented production build mechanism. A developer `localhost` endpoint in production output is a blocker unless it is proven to be inert third-party text.

## web.config

Generate a `web.config` for each IIS physical directory.

- Put specific API and WebSocket proxy rules before the SPA fallback.
- Use ARR/URL Rewrite reverse proxy targets that match the user-supplied backend port.
- Preserve path/query strings unless the application's existing proxy contract explicitly rewrites them.
- Enable WebSocket support for WebSocket routes and document the IIS WebSocket feature requirement.
- For an SPA using history routing, rewrite only non-file, non-directory browser routes to `index.html`.
- Do not add an SPA fallback for a purely static multi-page site.

Do not guess an API prefix or WebSocket path. If the repository does not prove it, ask.

## Local validation and server checklist

Check the generated directory, not the original build output:

- open the entry point through an HTTP server rooted at the packaged directory;
- request representative hashed assets and verify successful content responses;
- refresh a nested SPA route and confirm fallback behavior;
- compare important screens and flows with the baseline.

Do not require IIS locally. Put API/WebSocket proxy execution, actual-binding CORS/origin checks, IIS feature checks, and target smoke tests into the generated server checklist. Missing server results do not block local `READY`; an unknown proxy path, target, or required configuration still blocks because the deployment material itself would be incomplete.
