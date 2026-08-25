# Java adapter

Read this reference when any managed process runs on the JVM.

## Identify the runnable artifact

Use the repository's wrapper and original package command when available. Determine the exact main class and packaging plugin from the build, not from filename conventions. Confirm the result is a self-contained executable fat/uber JAR by inspecting it and actually running it from the generated backend directory.

Copy the confirmed artifact to a stable path such as `deploy/runtime/backend/<processName>/app.jar`. Do not publish a thin JAR while claiming pull-and-run unless every dependency and classpath element is packaged and the startup command explicitly uses them.

Preserve external configuration, JVM arguments, profiles, working directory, timezone, encoding, memory flags, and signal/shutdown behavior. Put secrets in server environment or protected external configuration, never in the repository.

## PM2 shape

Run Java through the required server Java executable or `java` on `PATH`, with the stable JAR path derived from `__dirname`. Use one stable unique PM2 name per Java process. Do not use a shell-specific command string when `script` plus argument array can express the launch.

## Validation

- Record the Java vendor and major version used to build and required on the server.
- Start the copied stable JAR from its deployed working directory.
- Verify the expected port owner, health endpoint, logs, configuration/profile, and graceful stop.
- Ensure no source-tree-relative resource was omitted.
- If the application uses native JNI libraries, validate Windows and CPU compatibility.

If a runnable package or matching Windows Java runtime cannot be proven, return `BLOCKED`.
