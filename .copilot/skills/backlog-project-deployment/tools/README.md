# GH Project Assistant: deployment and maintenance tools

Run these installed tools from the workspace containing your project artifacts.
Use Python 3.11+ in an activated environment with the parent skill's
`requirements.txt`, plus authenticated `gh` with repository and Project write
access. Credentials remain local; no token export or MCP configuration is required.

Classic tokens need `repo` and `project` for private-repository/Project writes;
`read:project` is insufficient for writes. Other credentials need equivalent access.

## Validate, preview, confirm, execute, verify

1. Select the existing owner/repository/Project and explicit source manifest.
2. Run the delivery skill's schema/hierarchy validator.
3. Preview remote changes with `--dry-run`.
4. Show counts, proposed changes, and `READY`, `READY_WITH_WARNINGS`, or `BLOCKED`.
5. Obtain confirmation; never proceed when blocked.
6. Rerun without the preview flag and verify the resulting fields/parent links.

```bash
python3 "$HOME/.copilot/skills/delivery-manifest-generation/tools/validate_delivery.py" \
  projects/example/output/delivery.yaml

python3 "$HOME/.copilot/skills/backlog-project-deployment/tools/deploy_backlog_complete.py" \
  --owner OWNER --repo REPO --project 1 \
  --source-yaml projects/example/output/delivery.yaml --dry-run
```

The preview performs read-only GitHub access checks and reports inventory, not
full schema validation or a guarantee of later write permissions.

## Tools

| Tool | Purpose | Preview |
| --- | --- | --- |
| `deploy_backlog_complete.py` | Reuse/create Feature and Story issues, link parents, add Project items, reconcile Epic field | `--dry-run` |
| `ensure_epic_field.py` | Create/reconcile Epic single-select options, preserving existing IDs/options | `--dry-run` |
| `backfill_epic_values.py` | Repair Epic values on existing mapped Project issues | `--dry-run` |
| `delete_backlog_issues.py` | Explicitly requested destructive cleanup of deployment-managed issues | Default; omit `--execute` |
| `deploy_backlog.sh` | Thin wrapper around the maintained Python deployer | Same flags |
| `deploy_backlog.py` | Deprecated compatibility entry point, no Project creation | Same flags |

The first three tools require `--owner`, `--repo`, `--project`, and
`--source-yaml`. Relative manifest paths are resolved in the calling workspace.
Deployment accepts `--scope features` or `--scope features-and-stories` (default).
Epics become field options, not issues. `--ignore-closed-issues` leaves closed
issues historical instead of reusing/reopening them.

Reusing an issue does not promise to update every existing issue body or Project
field. Use targeted maintenance for explicit metadata changes.

## Epic maintenance

```bash
python3 "$HOME/.copilot/skills/backlog-project-deployment/tools/ensure_epic_field.py" \
  --owner OWNER --repo REPO --project 1 \
  --source-yaml projects/example/output/delivery.yaml --dry-run

python3 "$HOME/.copilot/skills/backlog-project-deployment/tools/backfill_epic_values.py" \
  --owner OWNER --repo REPO --project 1 \
  --source-yaml projects/example/output/delivery.yaml --dry-run
```

Review the exact target and options/items before rerunning without `--dry-run`.
For parent verification/repair, use the separate `link-stories-to-features` skill.

## Destructive cleanup

Preview only:

```bash
python3 "$HOME/.copilot/skills/backlog-project-deployment/tools/delete_backlog_issues.py" \
  --owner OWNER --repo REPO --project 1
```

Only proceed on explicit user request, with the preview's exact confirmation:

```bash
python3 "$HOME/.copilot/skills/backlog-project-deployment/tools/delete_backlog_issues.py" \
  --owner OWNER --repo REPO --project 1 \
  --execute --confirm 'DELETE OWNER/REPO PROJECT 1'
```

This deletes repository issues, not just Project items. Selection is restricted
to issues in the specified Project and repository carrying a `Manifest ID`, or a
`Source ID` plus a backlog type label. Child issues are deleted first; unrelated
issues, other repositories, pull requests, and draft items are excluded.
Post-delete verification must find no remaining selected issues.

## Troubleshooting

- Missing dependencies: activate your environment and install the skill requirements.
- Access errors: verify `gh auth status` and access to the exact existing target.
- Missing source: provide `--source-yaml`; no personal project path is assumed.
- Missing/incorrect Epic values: preview field setup, then preview backfill.
- Incorrect parents: run link verification before confirmed repair.
- Transfers: use `backlog-issue-transfer`, not issue recreation or deletion.
