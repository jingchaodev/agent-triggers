---
status: accepted
---
# Match Rules are a small all/any/not tree over field operators, not CEL or Liquid

Operators in v1: equals, not_equals, contains, icontains, regex, in, exists, gt, lt. Rules are plain JSON/YAML so JSON Schema validates them and an LLM can regenerate them with a small, checkable target. Common Agents uses CEL asserts; CEL is more expressive but unbounded for a generated-by-LLM, public-contributed rule. Revisit if more than ~10% of Triggers need escape hatches (OPEN_QUESTIONS Q6).
