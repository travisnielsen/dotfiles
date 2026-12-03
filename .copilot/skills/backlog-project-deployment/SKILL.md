---
name: backlog-project-deployment
description: Deploy and reconcile delivery manifests with existing GitHub Projects, repair Epic metadata, and preview explicitly requested backlog cleanup
---

# Backlog Project Deployment Skill

## Purpose

Use this skill when the user is ready to deploy backlog data from `projects/example/output/delivery.yaml` into:

- An **existing** GitHub repository (with issues enabled)
- An **existing** GitHub Project (v2)
- A project custom single-select field named `Epic` (created if missing)

**CRITICAL:** This skill assumes the destination repository and project already exist.

## Workspace, tools, and confirmation

Run tools from the user's workspace using their installed paths under
`$HOME/.copilot/skills/backlog-project-deployment/tools/`. Pass `--source-yaml`
explicitly to deployment, Epic-field setup, and backfill commands; paths are
relative to the current workspace or absolute, never implicitly inside dotfiles.
Use an activated Python 3.11+ environment with this skill's `requirements.txt`.

Before any remote write, verify the target and manifest, run the delivery skill's
validator, preview the operation, and obtain user confirmation. Deployment,
`ensure_epic_field.py`, and `backfill_epic_values.py` support `--dry-run`; deletion
defaults to preview and requires its own `--execute` plus exact confirmation.
Use the deletion tool only for explicitly requested destructive replacement,
not routine maintenance. Report readiness as `READY`, `READY_WITH_WARNINGS`, or
`BLOCKED`; never proceed when blocked.

For ongoing maintenance, preview/reconcile Epic field options with
`ensure_epic_field.py`, repair existing item values with `backfill_epic_values.py`,
and hand parent repairs to `link-stories-to-features`. Deployment reuses matching
issues; it does not promise to overwrite every existing issue body or Project field.
For other field changes, inspect the current state and use a reviewed `gh` command
only when no packaged tool implements the requested operation.

## Feasibility Summary

This workflow is feasible and production-ready:

1. GitHub Project single-select fields are supported and can be created/updated via GraphQL.
2. GitHub GraphQL supports adding items to projects and setting single-select field values.
3. GitHub supports multiple issue forms in `.github/ISSUE_TEMPLATE/`.
4. Feature and User Story can be separate issue forms.

Important limits and constraints:

1. **Existing project requirement:** The destination project must already exist. Deployments do NOT create new projects.
2. **Sub-issue requirement:** Every User Story MUST be linked as a sub-issue of its parent Feature using the GitHub `addSubIssue` GraphQL mutation. This is NOT optional.
3. Issue templates are repository-level authoring aids. They are not auto-applied when creating issues via API unless the automation uses a template path or directly composes the issue body.
4. Custom fields (like `Epic`) may or may not exist in the project. The deployment verifies and creates if missing.
5. Single-select field option values must exist before setting item values.
6. Single-select fields support up to 50 options.
7. **Deployment is not successful unless Epic single-select field setup and validation complete without errors.**
8. **Issue deletion is destructive and explicit:** preview with `delete_backlog_issues.py`; execute only with both `--execute` and the exact target-bound `--confirm` value printed by the preview.
9. **Cleanup scope is narrow:** only issues from the requested repository that are present in the requested Project and carry deployment traceability (`Manifest ID`, or `Source ID` plus a `type:epic`, `type:feature`, or `type:story` label) are eligible.

## Required Inputs

Collect before deployment:

1. **GitHub owner** (org or user)
2. **Existing repository name** (must already exist)
3. **Existing owner-level Project number** (user or organization)
4. **Scope:** `features` or `features-and-stories` (Epic nodes become field options, not issues)
5. **Explicit delivery manifest path** via `--source-yaml`

## Source Mapping

Use `projects/example/output/delivery.yaml` as source of truth.

1. Epic nodes become options in project field `Epic`, with the Epic title as label text and Epic ID as the option description
2. Feature nodes: create repository issues, add to project, set `Epic` field to parent epic option
3. Story nodes: create repository issues, add to project, **AND link as sub-issues of their parent Feature issue**

> **CRITICAL:** Feature issues must be created before Story issues. Story issues must be linked to their parent Feature via GitHub's `addSubIssue` mutation (not just referenced in body text). This creates the native GitHub parent/child hierarchy visible in the issue sidebar and project views.

Recommended labels:

1. `type:feature` for features
2. `type:story` for stories
3. Existing metadata labels such as `layer:*` and `phase:*`

Manifest metadata mapping:

1. Put `source_id` in the issue body as `Source ID`; fall back to the work item's manifest `id` when `source_id` is absent.
2. Put the manifest `id` in the issue body as `Manifest ID` and use it for internal hierarchy/project bookkeeping.
3. Put optional `status`, `due_date`, `category`, and `notes` values in the issue body as source metadata.
4. Render `evidence` entries in the issue body as repository-relative references.
5. Render each Feature or Story `test_ids` entry as one item under a Test Cases section. Do not collapse individual IDs back into ranges.
6. Add a `phase:*` label only when `phase` is present. Never infer a phase during deployment.
7. Do not create a Source ID custom project field unless the user explicitly requests one.

## Deployment Sequence

### Optional Phase 0: Replace an existing deployed backlog

When the user explicitly requests removal and redeployment:

1. Run `tools/delete_backlog_issues.py` without `--execute` and review every selected issue.
2. Verify the Project title/URL, owner kind, repository, issue count, titles, and URLs match the requested target.
3. Execute using the exact confirmation value printed by preview. Stories are deleted before parent Features.
4. Require post-delete verification to report zero remaining deployment-managed issues.
5. Validate the new manifest, run deployment dry-run, then deploy and perform the normal Phase 5 verification.

Do not use cleanup to delete every repository issue, unrelated Project items, draft items, pull requests, or issues without deployment markers. Removing a Project item is not equivalent to deleting its repository issue; this workflow deletes the marked repository issues as requested.

### Phase 1: Verify Destination (EXISTING)

1. **Verify repository exists:** Confirm the target GitHub repository is accessible and has issues enabled.
2. **Verify project exists:** Confirm the target GitHub Project (v2) exists under the supplied owner.
3. **Save IDs:** Record the repository ID and project ID for subsequent steps.

### Phase 2: Configure Project Field Model

1. **Check for `Epic` field:** Query the project to see if a single-select field named `Epic` already exists.
	- If it exists: Skip to step 2b
	- If it doesn't exist: Create it via GraphQL mutation with options matching all Epics in `delivery.yaml`
2. **Build field option map:** Get all options for the `Epic` field and map: epic title → option ID.
3. **Validate coverage:** Ensure each Epic from `delivery.yaml` has a corresponding field option.
4. **Hard-fail on setup error:** If field creation/validation fails, stop deployment and report failure.

### Phase 3: Configure Repository Issue Templates (OPTIONAL)

If requested and issue templates don't exist, copy the forms from this skill's
`templates/` into the target workspace's `.github/ISSUE_TEMPLATE/`. Review before committing:

1. `feature.yml` - Template for Feature issues
2. `user-story.yml` - Template for Story issues

Each template should mirror relevant data from `delivery.yaml`:

1. Context/summary
2. Acceptance criteria checklist
3. Evidence/source fields
4. Metadata fields (layer, phase, data carrying if present)

### Phase 4: Materialize issues and project items

**Order matters:** Features MUST be created before Stories.

#### First-time deployment (creating new issues)

For each Feature:

1. Create issue via `createIssue` mutation. Record the returned `id` (`node_id`).
2. Add issue to project via `addProjectV2ItemById`.
3. **Automatically set project field `Epic`** to parent epic option ID via `updateProjectV2ItemFieldValue`.

For each User Story:

1. Create issue via `createIssue` mutation, passing `parentIssueId: <feature_node_id>` directly in the same call:
   ```graphql
   mutation {
     createIssue(input: {
       repositoryId: "<repo_node_id>",
       title: "[Story] ...",
       body: "...",
       labelIds: [...],
       parentIssueId: "<parent_feature_node_id>"
     }) {
       issue { id number }
     }
   }
   ```
2. Add issue to project via `addProjectV2ItemById`.
3. **Automatically set project field `Epic`** to parent epic option ID (matches parent Feature's epic) via `updateProjectV2ItemFieldValue`.

#### Re-linking existing issues

If issues already exist and need their parent set (or corrected), use the separate `addSubIssue` mutation with `replaceParent: true`:
```graphql
mutation {
  addSubIssue(input: {
    issueId: "<parent_feature_node_id>",
    subIssueId: "<story_node_id>",
    replaceParent: true
  }) {
    issue { number }
    subIssue { number }
  }
}
```

### Phase 5: Verification

1. Count check: expected vs created Features and Stories.
2. Field check: all Feature and Story items have `Epic` value set.
3. **Sub-issue check:** every Story has a `parent` set to its Feature — query with `parent { number }` on stories and confirm none are null.
4. Template check: both issue templates render in issue chooser.
5. Traceability check: each issue body includes its Source ID, Manifest ID, evidence, source manifest reference, and all linked test IDs when present.
6. Epic grouping check: Filter project by Epic field to verify Stories are visible when grouping by Epic.

## Implementation Strategy

Use the packaged scripts first. They execute authenticated GitHub CLI commands
and GraphQL through `gh api graphql`. Use direct `gh` only for inspection,
troubleshooting, or a requested operation not covered by a tool.

GitHub MCP is optional for inspection when requested or needed. Discover exposed
tools and schemas first; issue/PR access does not imply Project field/item access
or arbitrary GraphQL support. Use `gh` for missing capabilities. Keep deployment,
Epic reconciliation, hierarchy repair, transfer, and deletion on their packaged
workflows, including all previews and confirmations. For other requested writes,
use an available MCP mutation only when the user requests that backend, after
showing the exact change and obtaining confirmation; verify afterward.

MCP and CLI may use different identities. Report access errors, and do not silently
retry a failed/ambiguous write with the other backend. Inspect remote state before
retrying. Respect MCP-only requests by reporting unsupported operations as blocked.

Verify access with `gh auth status` without exporting or printing tokens.
Classic tokens need `repo` and `project` scopes for private-repository/Project
writes; `read:project` only permits reads. Other token types need equivalent
resource permissions. Authentication and permissions stay local; no MCP setup
or credentials are included in this framework.

## Core Operations (Via GitHub CLI)

1. Verify project exists (required)
2. Read project fields and single-select options
3. Create Feature issues — record `node_id` of each for use in step 4
4. Create Story issues with `parentIssueId` set at creation time (no extra mutation)
5. Add all issues to project
6. Update single-select Epic field value on Feature items
7. Set any additional project field values

> Use `addSubIssue` only when re-linking issues that already exist without a parent.

## Supporting Files

Keep executable artifacts in this skill directory so deployment behavior is packaged with the skill instructions.

1. `$HOME/.copilot/skills/backlog-project-deployment/tools/deploy_backlog_complete.py` (primary)
2. `$HOME/.copilot/skills/backlog-project-deployment/tools/ensure_epic_field.py` (mandatory Epic single-select setup and validation)
3. `$HOME/.copilot/skills/backlog-project-deployment/tools/deploy_backlog.sh` (shell wrapper; same flags as Python)
4. `$HOME/.copilot/skills/backlog-project-deployment/tools/deploy_backlog.py` (deprecated compatibility entry point; same flags, never creates Projects)
5. `$HOME/.copilot/skills/backlog-project-deployment/tools/README.md` (tool usage and troubleshooting)
6. `$HOME/.copilot/skills/backlog-project-deployment/tools/delete_backlog_issues.py` (guarded preview and destructive cleanup)
7. `tools/backfill_epic_values.py` (preview and repair existing Project Epic values)
8. `templates/feature.yml` and `templates/user-story.yml` (optional target-repository issue forms)

## Idempotency Rules

1. Reuse existing `Epic` field if present.
2. Reuse existing epic options by Epic ID description, legacy `ID — title` label, or exact title match; update matched options in place to preserve assignments.
3. Skip creating duplicate issues when `source_id`, or its manifest `id` fallback, is already recorded in the issue body.
4. When issues already exist without a parent: re-apply `addSubIssue` with `replaceParent: true`.
5. When creating fresh: use `parentIssueId` in `createIssue` — no re-link needed.
6. Make deployment safe to re-run.

When closed issues are historical and must remain untouched, pass `--ignore-closed-issues`. This excludes closed issues from reuse matching, so the deployment creates fresh issues while retaining normal idempotency for existing open issues.

## Output Contract

When executed, produce:

1. Deployment plan summary
2. Created resource references (repo URL, project URL)
3. Created/updated field and option summary
4. Created issue counts by type
5. Any skipped/conflicted items with reasons

Write local deployment plans and reports to `projects/<project-name>/output/`. Remote GitHub issues and Project items remain the deployment targets.
