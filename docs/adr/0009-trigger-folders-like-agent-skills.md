---
status: accepted
---
# A Trigger is a folder with TRIGGER.md, rules.yaml, samples/ and VERIFICATION.md, like an Agent Skill

Spec v1 started as one YAML file per Trigger plus a sibling `.samples/` directory. Agents choose Triggers the way they choose skills: by reading a short name and description, and loading the rest only when they enable or run one. So a Trigger is now a folder whose `TRIGGER.md` frontmatter has only three required fields (`name`, `description`, `source`) and optional `action.skill`, `status`, `tags` and `metadata`; its body is prose (what is observed, how it decides, false positives, known failures). The executable rule and the sample index are in `rules.yaml`; samples live in `samples/positive` and `samples/negative`; a `VERIFICATION.md` holds the verification record and is required whenever `status` is not `draft`. The normative text is [SPEC.md](../../SPEC.md), checked by `python -m tools.validate`. The runtime is a reference implementation and not part of the spec; it compiles a folder into the same single object as before, so rules, samples and behaviour were unchanged by the migration (checked by comparing the compiled objects of all 18 Triggers before and after).

Rejected: keeping every machine field in the frontmatter (it makes discovery read the whole rule); putting `status` only in VERIFICATION.md (an agent should be able to filter by status from the frontmatter alone); a separate samples manifest file (the index stays in `rules.yaml` next to the rule it tests).
