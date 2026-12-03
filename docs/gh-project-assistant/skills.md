# GH Project Assistant Skills

All six skills are installed through dotfiles' existing personal skill link.
Keep planning data in the selected workspace, not the installation checkout.

| Skill | Input | Result |
| --- | --- | --- |
| [delivery-manifest-generation](../../.copilot/skills/delivery-manifest-generation/SKILL.md) | Every project requirement artifact | Validated `delivery.yaml` |
| [test-catalog-generation](../../.copilot/skills/test-catalog-generation/SKILL.md) | Test documents and optional delivery manifest | Validated `test-catalog.yaml` and bidirectional traceability findings |
| [backlog-authoring](../../.copilot/skills/backlog-authoring/SKILL.md) | Delivery manifest | Reviewed issue drafts and acceptance criteria |
| [backlog-project-deployment](../../.copilot/skills/backlog-project-deployment/SKILL.md) | Explicit manifest and existing GitHub target | Deployment/reconciliation, Epic maintenance, or guarded cleanup |
| [link-stories-to-features](../../.copilot/skills/link-stories-to-features/SKILL.md) | Existing repository and Feature:Story pairs | Verified/repaired parent hierarchy |
| [backlog-issue-transfer](../../.copilot/skills/backlog-issue-transfer/SKILL.md) | Existing source/target repositories and Project | Staged native transfer with checkpoint and metadata verification |

Inputs live in `projects/<project-name>/input/`; local outputs live in
`projects/<project-name>/output/`. Resolve both relative to the working workspace.
Installed schemas and tools are resources of the skills, not workspace files.

The [gh-project-assistant agent](../../.copilot/agents/gh-project-assistant.agent.md)
selects the workflow. Every remote write requires a preview, user confirmation,
and post-write verification. No workflow creates a GitHub Project.

See [setup, maintenance examples, and migration notes](README.md).
