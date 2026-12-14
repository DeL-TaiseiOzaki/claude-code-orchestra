# codex_consult.py output

Detail for `../SKILL.md` § How to Consult.

The wrapper prints exactly one JSON object: `{ok, exit_code, model, family, effort, model_source, catalog_source, caller, label, sandbox, write_access, edits, timed_out, duration_sec, prompt_file, response_file, response_verified, stderr_file, response_chars, response_head, artifacts, warnings, error}`. `model_source` is `flag`, `env`, `resolved`, or `cli-default`; read `warnings` for fallbacks. `response_head` is only a ~400-char preview — read the file at `response_file` for the full response, and `stderr_file` (non-null whenever Codex wrote to stderr) when diagnosing a failure.
