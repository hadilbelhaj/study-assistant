---
title: "Documentation audit"
description: "Use this inventory to distinguish the current reader guides from earlier project notes."
---

Use this inventory to distinguish the current reader guides from earlier project notes.

This audit covers the pages present in the working tree before the reorganization.
“Mixed” means the page served more than one reader goal. The type column gives its
primary purpose. The paths describe the original files, including local evaluation work.
You can now find the handover notes in `documentation/notes/`, the evaluation
guides in `documentation/evaluation/` and the site in `documentation/src/content/docs/`.

| Original page | Type | Mixed | Gap and disposition |
| --- | --- | --- | --- |
| `README.md` | Reference | Yes | Setup, deployment, results and benchmark commands competed for space. Use a short map to dedicated pages. |
| `docs/PROJECT_CONTEXT.md` | Explanation | Yes | The 20/5 limits and CPU deployment are historical. Keep this handover out of the reader site. |
| `docs/DEVELOPMENT_STATUS.md` | Reference | Yes | Historical measurements and proposed work share a timeline. Keep the dated log separate. |
| `documentation/index.html` | Explanation | Yes | Starlight replaced the static portfolio. The [CI/CD workflow](../../explanation/ci-cd/) publishes only the checked site in `documentation/dist/`. |
| `evaluation/README.md` | Reference | Yes | Directory map also discusses judge selection. Separate manual results from ongoing judge trials. |
| `evaluation/manual/README.md` | How-to | Yes | Commands, provenance and scoring rules share a page. Separate reproduction from results. |
| `evaluation/manual/PROMPT_RESEARCH.md` | Explanation | Yes | Distinguish the proposal and pilot from the prompt in `generate.py`. |
| `evaluation/deepeval/README.md` | How-to | Yes | Setup, grading, comparison and private checkpoints coexist. Exclude unfinished scores from the baseline. |
| `evaluation/deepeval/datasets/golden/README.md` | How-to | Yes | Authoring and schema notes concern a separate private dataset. Keep those labels separate. |
| `evaluation/deepeval/judges/README.md` | Explanation | Yes | Provider contracts and test commands accompany architecture notes. Keep provider setup outside the local tutorial. |
| `evaluation/deepeval/docs/PROVIDER_CHECKS.md` | Reference | Yes | A dated provider check cannot establish a current free allowance. |
| `evaluation/deepeval/docs/RAGAS_VS_DEEPEVAL.md` | Explanation | Yes | Comparison includes examples. Separate framework selection from measured results. |
| `.clone-ui/NOTES.md` | Reference | No | Historical interface checks describe an earlier design. |
| `.clone-ui/lessons.md` | Explanation | No | Design notes have no role in setup. |
| `AGENTS.md` | Reference | Yes | Contributor instructions and project constraints belong outside the reader site. |

The missing paths were a first answer without private PDFs, safe index experiments,
a code-derived interface reference and a way to check links and metrics at build time.
Application screens, installed dependencies, caches and private generated reports
are outside the page inventory.

Last verified · 2026-12-29
