---
name: backlog-issue-transfer
description: Safely transfer existing backlog issues between repositories with gh issue transfer while preserving Project metadata and hierarchy
---

# Backlog Issue Transfer Skill

## Purpose

Use this skill to move existing GitHub Issues from one repository to another repository owned by the same user or organization while keeping the existing GitHub Project.

This workflow uses `gh issue transfer`. It does not recreate issues and therefore preserves GitHub's native issue history and redirects.

## Required Inputs

1. Source repository in `OWNER/REPO` form
2. Target repository in `OWNER/REPO` form
3. Existing Project owner and number
4. A project-scoped checkpoint path, normally `projects/<project-name>/output/issue-transfer-state.json`
5. Whether to select only deployment-managed backlog issues or every source-repository issue in the Project

The source and target repositories must have the same owner. Both repositories and the existing Project must remain in place.

## Safety Rules

1. Never transfer issues before creating and reviewing a plan.
2. Default selection is narrow: an issue must be in the specified Project and source repository and contain a `Manifest ID`, or contain a `Source ID` plus a `type:epic`, `type:feature`, or `type:story` label.
3. Use `--include-all-project-issues` only when the user explicitly wants every source-repository issue in the Project.
4. Every mutating stage requires `--execute` and the exact target-bound confirmation printed by its preview.
5. Prepare matching labels and milestones before transferring any issue.
6. Transfer one complete Feature subtree as a pilot before bulk transfer.
7. Persist the checkpoint after every successful issue transfer so interrupted runs can resume safely. The checkpoint records the post-transfer node ID when GitHub changes issue identity.
8. Restore Project membership, supported Project field values, and Feature-to-Story links after transfer.
9. Do not delete source issues. Native transfer moves them and leaves redirects.
10. Stop on metadata conflicts, closed issues, unexpected repository ownership, or an issue found in neither the expected source nor target.
11. Optionally create and verify a read-only issue backup before preparing or transferring. Backup is recommended but not required.

## Staged Workflow

The supporting tool is `tools/transfer_project_issues.py`.

### Stage 1: Plan

Read-only. Captures the selected issues, repository metadata, Project field values, and native parent relationships.

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py plan \
  --source OWNER/SOURCE_REPO \
  --target OWNER/TARGET_REPO \
  --project-owner OWNER \
  --project 1 \
  --state projects/<project-name>/output/issue-transfer-state.json
```

Review the issue count, pilot Feature, labels, milestones, field values, and confirmation values. Back up or securely retain the checkpoint until migration validation is complete; project output directories may be gitignored.

GitHub only transfers open issues. By default, planning fails when a selected issue is closed. Add `--skip-closed` to explicitly exclude closed issues and record them in the checkpoint.

### Optional Stage 2: Back up and verify selected issues

Create a read-only export before any transfer:

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py backup \
  --state projects/<project-name>/output/issue-transfer-state.json \
  --output projects/<project-name>/output/issue-transfer-backup
```

Omit `--output` to create a timestamped directory beside the checkpoint. The destination must not already exist, preventing accidental overwrite of an earlier backup.

The export includes:

- Full REST issue records, including bodies, authors, timestamps, labels, milestones, and assignees
- Every issue comment
- Issue and comment reactions
- Issue timeline events
- The planned Project item ID, writable Project field values, and parent relationship
- A manifest with issue counts, source/target/Project identity, and a SHA-256 checksum for every issue artifact

Verify the backup locally:

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py backup-verify \
  --state projects/<project-name>/output/issue-transfer-state.json
```

`backup-verify` uses the backup path recorded in the checkpoint, or accepts `--backup <directory>`. It checks source and Project identity, issue count and node IDs, JSON structure, safe file paths, and every checksum. It does not call GitHub and can be run again after transfer.

This backup is an audit and reconstruction artifact, not a byte-for-byte GitHub restore image. Recreated issues cannot preserve original GitHub authorship, timestamps, issue numbers, notifications, or all timeline semantics.

### Stage 3: Prepare target metadata

Preview:

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py prepare \
  --state projects/<project-name>/output/issue-transfer-state.json
```

Execute only after reviewing the preview:

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py prepare \
  --state projects/<project-name>/output/issue-transfer-state.json \
  --execute \
  --confirm 'PREPARE OWNER/SOURCE_REPO TO OWNER/TARGET_REPO PROJECT OWNER#1'
```

This creates missing labels and exact matching milestones in the target. Existing labels are reused by name. An existing milestone with the same title but a different due date is a hard conflict. Transfer stages recheck this metadata immediately before moving issues and restore missing issue labels or milestones after each transfer.

### Stage 4: Pilot a Feature subtree

Preview the automatically selected pilot or choose a Feature issue explicitly:

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py pilot \
  --state projects/<project-name>/output/issue-transfer-state.json

python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py pilot \
  --state projects/<project-name>/output/issue-transfer-state.json \
  --feature 49
```

Execute with the exact confirmation printed by preview. The tool transfers the Feature and its selected child Stories, then restores Project metadata and hierarchy.

### Stage 5: Verify the pilot

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py verify \
  --state projects/<project-name>/output/issue-transfer-state.json
```

Inspect the pilot in GitHub before continuing. Confirm issue history, assignees, labels, milestone, Project Status/Epic values, and parent links are correct.

### Stage 6: Transfer the remaining batch

Preview:

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py transfer \
  --state projects/<project-name>/output/issue-transfer-state.json
```

Execute with the exact confirmation printed by preview. Already transferred issues are skipped by node ID, making the stage resumable.

### Stage 7: Final verification

```bash
python3 $HOME/.copilot/skills/backlog-issue-transfer/tools/transfer_project_issues.py verify \
  --state projects/<project-name>/output/issue-transfer-state.json \
  --require-complete
```

Migration is complete only when every selected issue is in the target repository, every issue is in the Project, restorable field values match, and all captured parent links are valid.

## Metadata Behavior

GitHub natively retains comments and assignees. Labels are retained when the target has a label with the same name. Milestones are retained when the target has a milestone with the same name and due date.

The tool additionally snapshots and restores these Project field types:

- Single select, including Status and Epic
- Text
- Number
- Date
- Iteration

Repository-owned Project fields such as Labels, Assignees, Milestone, and Repository are verified through issue metadata rather than written as Project field values.

## Output Contract

The checkpoint contains:

- Immutable source issue node IDs
- Original and transferred issue numbers and URLs
- Labels, milestones, assignees, and state
- Project item IDs and supported field values
- Parent issue relationships
- Per-issue transfer status and errors
- Preparation and verification timestamps
- Optional backup path, manifest checksum, and backup verification status

The optional backup directory contains a checksum manifest and one self-contained JSON artifact per selected issue.

Write the checkpoint under `projects/<project-name>/output/`. Do not write generated artifacts to project input directories.

## Prerequisites

- `gh` installed and authenticated
- Active token with `repo` and `project` scopes
- Write access to both repositories
- Update access to the existing Project
- Issues enabled in both repositories
- Every selected issue is open; GitHub only transfers open issues

## Recovery

- If preparation fails, resolve the reported label or milestone conflict and rerun `prepare`.
- If transfer stops, rerun the same stage. Issues already found in the target are reconciled instead of transferred again.
- If a Project item is missing, rerunning transfer or verify will report it; transfer stages re-add missing items.
- If a parent link is missing after both issues have moved, rerun the relevant transfer stage to reapply `addSubIssue`.
- Do not regenerate or delete issues as a shortcut. Preserve the native transfer history unless the user explicitly chooses a different migration strategy.
