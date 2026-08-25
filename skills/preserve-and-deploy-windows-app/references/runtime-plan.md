# Reviewed runtime plan

Read this reference immediately before running `prepare_runtime.py`. The plan is a JSON file created only after reconnaissance and user confirmation. It is packaging input, not a substitute for investigation.

## Required top-level fields

```json
{
  "applicationName": "project-directory-name",
  "target": {
    "os": "Windows Server 2022",
    "architecture": "x64",
    "runtimes": { "node": "20.x", "pm2": "5.x" }
  },
  "build": {
    "commands": ["original build command"],
    "validation": { "baseline": "passed", "regression": "passed" }
  },
  "frontends": [],
  "processes": [],
  "excludedProcesses": [],
  "persistentDirectories": [],
  "validation": {
    "preservation": "passed",
    "runtimeStart": "passed"
  }
}
```

`applicationName` must exactly equal the selected project directory name. The target OS must be Windows. Git is optional during local preparation. Record unavailable or failed local preparation validation honestly; a required failed or ambiguous local check keeps the final status `BLOCKED`. Record IIS, PM2, server port ownership, target health, and other server-only checks separately as deferred deployment checks; their absence does not block local `READY`.

## Frontend record

```json
{
  "name": "portal",
  "source": "apps/portal/dist",
  "port": 5186,
  "bindingIp": "*",
  "hostName": "",
  "spa": true,
  "proxies": [
    {
      "name": "api",
      "pathPrefix": "/api",
      "targetProcess": "api",
      "websocket": false
    }
  ]
}
```

`source` is the complete existing production output and must contain `index.html`. Use one record per IIS site. Proxy prefixes and targets must be proven from the application; do not infer them.

## Process record

```json
{
  "name": "api",
  "kind": "node",
  "source": "server/dist",
  "script": "server.js",
  "interpreter": "node",
  "args": [],
  "listens": true,
  "port": 3015,
  "portBinding": { "type": "env", "name": "PORT" },
  "environmentExample": {
    "NODE_ENV": "production",
    "PORT": "3015",
    "API_TOKEN": "<set-on-server>"
  }
}
```

Use `port: null` and `listens: false` for a worker/scheduler that does not listen. Every listening process must state how the confirmed port reaches the unchanged application:

- Environment: `{"type":"env","name":"PORT"}`; the example value must equal the port.
- Argument: `{"type":"arg","value":"--port=3015"}`; the exact value must exist in `args`.
- Packaged configuration: `{"type":"file","path":"config/production.json"}`; the UTF-8 file must be in the process source and contain the confirmed port.

Sensitive environment names accept only empty, `<placeholder>`, or `${SERVER_VALUE}` examples. Concrete non-secret environment values enter PM2; placeholder values do not.

Every discovered process must appear in `processes` or in `excludedProcesses`. An exclusion requires `name`, a concrete `reason`, and `"userConfirmed": true`; the packager rejects unconfirmed exclusions.

### Stable Java JAR

```json
{
  "name": "api",
  "kind": "java",
  "source": "server/target/service-1.2.3.jar",
  "artifactName": "app.jar",
  "script": "app.jar",
  "interpreter": "java",
  "jvmArgs": ["-Xmx512m"],
  "args": ["--spring.profiles.active=prod"],
  "listens": true,
  "port": 3015,
  "portBinding": { "type": "env", "name": "SERVER_PORT" },
  "environmentExample": { "SERVER_PORT": "3015" }
}
```

The source must already be a verified executable fat JAR. `artifactName` provides the required stable runtime name; `jvmArgs` are placed before `-jar`, and application `args` after the JAR.

## Persistent directory record

```json
{
  "name": "uploads",
  "serverPath": "C:/Procurement/Data/application/uploads",
  "purpose": "User uploads"
}
```

Every writable persistent path must be outside `C:/Procurement/Apps/<applicationName>`. Document the environment/configuration that points the unchanged application to it, plus ACL and backup requirements.
