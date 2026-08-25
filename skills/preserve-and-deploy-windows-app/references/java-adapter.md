# Java adapter

Read this reference when any managed process runs on the JVM.

## Identify the runnable artifact

Use the repository's wrapper and original package command when available. Determine the exact main class and packaging plugin from the build, not from filename conventions. Confirm the result is a self-contained executable fat/uber JAR by inspecting it and, when a matching local Java runtime is available, running it from the generated backend directory.

Copy the confirmed artifact to a stable path such as `deploy/runtime/backend/<processName>/app.jar`. Do not publish a thin JAR while claiming pull-and-run unless every dependency and classpath element is packaged and the startup command explicitly uses them.

Preserve external configuration, JVM arguments, profiles, working directory, timezone, encoding, memory flags, and signal/shutdown behavior. Put secrets in server environment or protected external configuration, never in the repository.

## PM2 shape

Run Java through the required server Java executable or `java` on `PATH`, with the stable JAR path derived from `__dirname`. Use one stable unique PM2 name per Java process. Do not use a shell-specific command string when `script` plus argument array can express the launch.

## Validation

- Record the Java vendor and major version used to build and required on the server.
- Start the copied stable JAR from its generated working directory when a matching local Java runtime is available.
- Perform locally feasible health, configuration/profile, log, and graceful-stop checks. Defer target port-owner and server health checks to the generated server runbook.
- Ensure no source-tree-relative resource was omitted.
- If the application uses native JNI libraries, validate Windows and CPU compatibility.

If the runnable package cannot be proven, return `BLOCKED`. A missing local Windows Java runtime does not itself block `READY`; record the required server Java version and exact target startup check. Do not require local PM2.
