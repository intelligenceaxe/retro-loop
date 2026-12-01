# Provenance — vendored skills

The two SKILL.md files in this folder are vendored copies of the skills
**verification-repair-loop** and **agent-retrospective**, ingested
2026-11-30 from the Drive model-skills-drop into memjar/cortana as
`skills/<name>/SKILL.md` (commit e83f3bb2, branch
cortana/skills-ingestion-drive-rewire-2026-11-30). The originals are
untouched; these copies exist so the retro-loop package is self-contained.

Honest gap: the scripts both skills describe (scripts/repair_loop.py,
scripts/retro.py), their references, templates and tests were NOT part of
the ingestion — only the SKILL.md files landed. The retro-loop
orchestrator (../retro_loop.py) implements the cycle layer against the
SKILL.md specifications and states this plainly wherever it matters.
