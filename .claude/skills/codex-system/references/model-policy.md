# Codex Model Policy: version check and fallbacks

Detail for `../SKILL.md` § Model Policy.

The catalog comes from the installed CLI, so an outdated CLI hides newer models. Two guards make that visible instead of silent:

- The cache records which `codex` executable it was read from (real path, size, mtime, ctime, inode). After an upgrade or reinstall the next call refetches the catalog; `--refresh` is no longer needed.
- `model_policy.version_check` in `cli.json` runs `codex --version` and `npm view @openai/codex version` (dist-tag `latest`) whenever the catalog is refetched, and stores both in the cache. While the installed CLI is older, every call warns `codex CLI <installed> is older than the latest release <latest>; its catalog may not list the newest models. Update: npm install -g @openai/codex@latest`. `model_resolver.py --cli codex` reports both as `cli_version` and `latest_cli_version`. If either query fails (no `npm`, offline, timeout, unparseable output), there is no warning and the call is not failed; the check is retried on the next refetch. Nothing is updated automatically.

Fallbacks, all reported in `warnings`:

- Catalog unreachable: a stale cache is used when one exists (`catalog_source: "stale-cache"`, with a note when the cache was read from a different `codex` executable); otherwise no model flag is sent and Codex runs its own default model (`model_source: "cli-default"`).
- `--top` when the top family is absent from the catalog: the default family is used.
- An explicit `--family` that cannot be resolved fails the call (exit `3`, no Codex run).
- `CODEX_MODEL` set (for example left in an older project's `.claude/settings.json`) pins that exact model with `model_source: "env"` and a warning; unset it to follow the newest `sol` again. `--model`, `--family` and `--top` beat it.
