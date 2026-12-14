# Spike: prototype acceptance checks

Read by `/spike` (`../SKILL.md`) after a Codex prototype run. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Acceptance checks

`ok: true` from the wrapper
means `codex exec` exited 0 -- nothing more. Per the Guardrails in
`.claude/rules/cli-contract.md`, the caller runs the acceptance checks; a
write-enabled delegated CLI is never trusted on its self-report, and nothing
else stops a stray edit from this run. Run both, in this order:

```bash
python3 .claude/skills/_shared/workspace.py --skill spike --slug {slug} --verify --require prototype_dir
python3 .claude/skills/_shared/verify_delegation.py --base HEAD --forbid-outside {paths.prototype_dir}
```

The first exits 2 when `{paths.prototype_dir}` holds no non-trivial file --
i.e. Codex reported success and wrote nothing. Read `verify.missing` /
`verify.empty` to see which key failed.
The second collects the diff evidence: `deletions`, `placeholders`,
`weakened_tests`, `out_of_scope_files`. Its `verdict` is always
`needs-review` -- it reports evidence and never accepts on your behalf. Read
the payload yourself: any path in `out_of_scope_files` means a throwaway
prototype wrote outside its directory, and must be reverted before the
evidence is used.
