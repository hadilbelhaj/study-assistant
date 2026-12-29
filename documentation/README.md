# Documentation map

Use this directory to find the public site, its checks and the project notes.

| Where to look | What you’ll find |
| --- | --- |
| [Overview](src/content/docs/index.mdx) | Starlight entry page and links to the guides, reference and explanations |
| [CI/CD](src/content/docs/explanation/ci-cd.md) | The five checks, two publishing jobs and manual API release |
| [Sidebar](astro.config.mjs) and [public assets](public/workflow.svg) | Navigation and the shared architecture diagram |
| [Writing and verification](STYLE.md) | Local preview, build and validation commands |
| [Reference generator](tools/generate.py) and [link checker](tools/check_links.py) | Checks that run in [GitHub Actions](../.github/workflows/ci.yml) |
| [Manual results](tools/manual.py) and [DeepEval results](tools/judge_results.py) | Checks against the numeric snapshots in `tools/` |
| [Evaluation guides](evaluation/README.md) | Benchmark instructions and research notes |
| [Project context](notes/PROJECT_CONTEXT.md), [development history](notes/DEVELOPMENT_STATUS.md) and [DeepEval follow-up](notes/DEEPEVAL_FOLLOW_UP.md) | Historical handovers and deferred work |

GitHub publishes only the generated `dist/` directory to Vercel. Keep edits in
the source files. Run evaluation commands from the repository root.

Last verified · 2026-12-29
