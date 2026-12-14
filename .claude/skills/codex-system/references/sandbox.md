# Codex Sandbox: history and edit records

Detail for `../SKILL.md` § Sandbox Modes.

## Why the default is `danger-full-access`

The wrapper used to default to `read-only` — deliberately stricter than a bare `codex exec` — which meant the access Codex had depended on whether it was reached through the wrapper or directly, and neither call site said so. Aligning the two removes that divergence; what has *not* changed is that the wrapper always sends `--sandbox` explicitly, so the granted access is readable in the command rather than inherited from a config file, and `approval_policy` is not sent because `codex exec` already defaults to `never`, and `--config` keys naming a sandbox or approval setting stay refused.
