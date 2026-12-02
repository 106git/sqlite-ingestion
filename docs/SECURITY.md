# Isolation, security and public-release boundaries

- The HTTP listener binds only 127.0.0.1.
- Host and Origin checks plus a per-launch control token guard mutations. No wildcard CORS.
- Only fixed actions are accepted; bounded JSON requests do not accept shell commands or paths.
- At most one demo worker writes at a time.
- Worker output must remain under this application's .runtime directory.
- The source pipeline uses authored example.invalid identities and synthetic fixture URIs.
- Runtime imports do not load personal configuration, auth libraries, original repositories or live providers.
- Search uses named SQL and literal FTS tokens with bound parameters and read-only connections.
- A restrictive CSP forbids external scripts/styles/connections and framing.
- The curated static interface has no external fonts, images, CDN, analytics or telemetry.
- Failure controls terminate only their own standalone synthetic worker, never another process.
- .runtime and .venv are private local artifacts and excluded from a release package.

The demo token is a local CSRF control, not multi-user authentication. This is not a hardened public hosting service. Do not bind it through a tunnel, reverse proxy or public interface without separate security work and authorisation.

Before public release: confirm code redistribution/licences and third-party notices, inspect the clean package and any future Git history, verify every screenshot, and authorise publication. Original private inventory reports, mailbox data, tokens, operational logs and licensed market feeds must never be copied into that package.

No public repository, hosting, deployment, recurring task or external service was created.
