# Integration: hierarchy maintenance

The GH Project Assistant deployer links new Stories to Features during creation.
Use this skill to inspect or repair older issues, reassign a Story, or verify
hierarchy after issue transfer.

## Verify before repair

Run from the target workspace with authenticated `gh`. Replace the repository
and illustrative issue numbers with the user's exact target:

```bash
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" \
  --repo OWNER/REPO --links "109:232,109:233" --verify-only --verbose
```

Show the current parent, desired parent, and every affected issue. Obtain user
confirmation before removing `--verify-only`, then verify the same pairs again.
`replaceParent: true` means repair can reassign an already-parented Story.

## Deployment

Validate the manifest and preview deployment first:

```bash
python3 "$HOME/.copilot/skills/delivery-manifest-generation/tools/validate_delivery.py" \
  projects/example/output/delivery.yaml

python3 "$HOME/.copilot/skills/backlog-project-deployment/tools/deploy_backlog_complete.py" \
  --owner OWNER --repo REPO --project 1 \
  --source-yaml projects/example/output/delivery.yaml --dry-run
```

After review and confirmation, run deployment without `--dry-run`. Use actual
deployed issue numbers for hierarchy verification; manifest IDs are not GitHub
issue numbers. Do not infer issue numbers from list order or titles.

## Transfer and ongoing maintenance

Use `backlog-issue-transfer` for native cross-repository transfers. Its staged
workflow captures and restores parents and Project metadata; preserve its
checkpoint and verify the pilot before transferring the remaining issues.

Use `backlog-project-deployment/tools/backfill_epic_values.py --dry-run` to
preview Epic-field repairs independently of parent links. Other Project field
changes require inspection and a reviewed tool/`gh` command.

The [skill](SKILL.md) documents linking parameters and error handling. The
[assistant guide](../../../docs/gh-project-assistant/README.md) covers setup
and the complete planning/maintenance workflow.
