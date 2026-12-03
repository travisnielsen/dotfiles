---
name: backlog-authoring
description: Generate or refine industry-aligned Epic, Feature, and User Story drafts from project-scoped delivery manifests for GitHub Projects
---

# Backlog Authoring Skill

## Use This Skill When

- The user asks to generate or refine backlog issues from `projects/<project-name>/output/delivery.yaml`.
- The user asks to map delivery phases to project board status.
- The user asks for issue templates with acceptance criteria.
- Preparing backlog for deployment via backlog-project-deployment skill.

## Inputs

- Primary: `projects/<project-name>/output/delivery.yaml`

## Industry-Aligned Hierarchy Definitions

Use these working definitions consistently. Agile frameworks do not share one universal Epic/Feature/Story taxonomy—the Scrum Guide, for example, uses the broader term Product Backlog Item—so treat these as common industry-aligned definitions adapted to this repository's `Epic -> Feature -> User Story` schema.

### Epic

A large, strategic body of work organized around a measurable business or user outcome. An Epic:

- States the outcome or problem to solve, not a technical solution or project task.
- Is too large for one iteration and normally spans multiple Features, teams, phases, or releases.
- Provides the strategic boundary and success measures for its child Features.
- Must contain one or more Features and must not contain User Stories directly.

### Feature

A cohesive, user- or business-recognizable capability that advances one Epic outcome. A Feature:

- Describes valuable behavior or capability rather than a component, activity, or implementation layer alone.
- Is smaller than an Epic and should be independently demonstrable and releasable where practical.
- Should fit within one delivery phase or release horizon; split it when it spans unrelated outcomes or cannot be meaningfully accepted as a whole.
- Must belong to exactly one Epic and contain one or more User Stories.

### User Story

The smallest independently valuable, testable backlog item in this hierarchy, expressed from a user's or stakeholder's perspective. A User Story:

- Identifies who needs the capability, what they need, and why it matters; prefer `As a <role>, I want <capability>, so that <benefit>` when the source supports those facts.
- Represents a vertical slice of observable value rather than a technical task or architecture layer.
- Is small enough to complete within one iteration and satisfies INVEST: Independent, Negotiable, Valuable, Estimable, Small, and Testable.
- Must belong to exactly one Feature and include objective, testable acceptance criteria.

### Decomposition Rules

- Preserve the hierarchy: `Epic -> Feature -> User Story`; do not skip or invent levels.
- Split by distinct outcome, user journey, business rule, workflow, or independently testable behavior—not by frontend/backend/database tasks.
- Keep implementation tasks beneath a User Story or in its checklist; do not promote them to Features or User Stories unless they deliver independently recognizable value.
- Do not invent a persona, benefit, metric, or scope detail absent from the source. Record the gap as an explicit assumption or clarification need.
- Use stable IDs and evidence from `delivery.yaml`; never change hierarchy solely to make issue drafting easier.

## Authoring Quality Gates

Before emitting a draft, verify:

- **Epic:** outcome-focused, measurable where evidence permits, and supported by at least one Feature.
- **Feature:** contributes directly to its parent Epic, describes a cohesive capability, and is supported by at least one User Story.
- **User Story:** has clear value, an exact parent Feature, iteration-sized scope, and acceptance criteria that can produce an unambiguous pass/fail result.
- **Acceptance criteria:** describe observable outcomes and relevant boundaries; avoid vague terms such as "works," "supports," "properly," or "user-friendly" without a measurable condition.
- **Traceability:** every item includes its stable Source ID and available source evidence; Features and User Stories preserve any `test_ids` links as individual, de-duplicated test IDs; assumptions are clearly labeled rather than presented as facts.
- **Test placement:** test IDs default to the User Story whose requirement or acceptance criteria they verify. Feature-level test IDs are limited to tests spanning multiple Stories or validating a Feature-level quality or end-to-end concern; do not duplicate child Story tests on the Feature.
- If an item fails a gate, refine or split it when supported by evidence; otherwise flag it for clarification instead of fabricating missing details.
- Flag missing owners or priorities in the review before remote issue creation.
  Do not invent those assignments or add unsupported fields to the manifest.

## Outputs

- Write generated issue drafts and supporting reports to `projects/<project-name>/output/`.
- Use a descriptive Markdown filename such as `backlog-draft.md` unless the user specifies another format or name.
- Do not write generated artifacts into the project's `input/` directory.

## Implementation Tools

This skill creates local drafts, not remote issues. Hand deployment to
`backlog-project-deployment`, using its packaged scripts and authenticated GitHub
CLI. Verify the selected token has repository access and Project write permissions;
`read:project` alone cannot update a Project. Do not copy credentials or assume any
particular MCP configuration is installed.

## Workflow

1. Read and summarize source hierarchy from `projects/<project-name>/output/delivery.yaml`.
2. Classify and review each item against the hierarchy definitions and decomposition rules.
3. Flag ambiguous, oversized, solution-only, or task-shaped items; refine or split only when source evidence supports it.
4. Propose issue list grouped by Epic and Feature.
5. Draft objective acceptance criteria as GitHub-ready checklists.
6. Apply the authoring quality gates before writing output.
7. Suggest labels (format: `type:*`, `layer:*`, `phase:*`).
8. Suggest project status mapping.
9. Include source references and linked test IDs for traceability (Source ID and `test_ids` from delivery.yaml).
10. **For deployment:** Hand off to backlog-project-deployment, preview remote changes, and obtain user confirmation before writes.

## Hierarchy Constraint (NON-NEGOTIABLE)

User Stories are **sub-issues of Features**. This is a hard requirement, not a recommendation:

- Features are created first.
- Each Story passes `parentIssueId: <feature_node_id>` directly in its `createIssue` call — the relationship is established at creation with no extra round-trip.
- The `Feature:` field in each story body must contain the exact title of the parent Feature issue (used for mapping when re-linking existing issues).
- Never deploy stories without first resolving the parent feature `node_id`.
- Use `addSubIssue` only when re-linking issues that already exist without a parent.

See backlog-project-deployment skill Phase 4 for the exact mutations and ordering.

## Output Template

- Issue Title
- Context
- Scope
- Acceptance Criteria (checklist items)
- Suggested Labels
- Suggested Project Status
- Test IDs (one linked test case per list item, when present)
- Source Reference (stable ID from projects/<project-name>/output/delivery.yaml)
