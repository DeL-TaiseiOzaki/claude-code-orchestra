# Team Execute: review dimensions

Read by `/team-execute` (`../SKILL.md`) in Step 2-2, and by each reviewer for its dimension's focus.

| Dimension | Review it when the change… | Report key | Focus |
|-----------|----------------------------|------------|-------|
| Security | touches authentication or authorization, external input handling, secrets or credentials, permissions, crypto, or builds SQL / shell / HTML from data | `review_security` | Hardcoded secrets, injection, input validation gaps, authn/authz, sensitive data in logs or errors, dependency risk. Reference: `.claude/rules/security.md`. Severity Critical / High / Medium / Low |
| Quality | adds or reshapes non-trivial logic, a module boundary, or a public interface | `review_quality` | `.claude/rules/coding-principles.md`, library constraints (`.claude/docs/libraries/`), naming, structure, duplicated or dead code. Severity High / Medium / Low |
| Test coverage | changes behaviour: new or modified code paths, a fixed bug | `review_tests` | Untested happy paths, error cases, boundaries; weakened or order-dependent tests; unmocked external dependencies. Reference: `.claude/rules/testing.md`. Priority High / Medium / Low |
