# Link Stories to Features - Usage Examples

Quick command references for common linkage scenarios.

## Prerequisites

```bash
# Ensure gh CLI is authenticated with repo scope
gh auth refresh --scopes repo
```

## Single Feature with Multiple Stories

Link all 4 stories for Feature E5-E5-F1 (#109):

```bash
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "109:232,109:233,109:234,109:235" \
  --verbose
```

## Full Epic Linkage (E5)

Link all 18 stories in Epic 5 to their parent features:

```bash
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "109:232,109:233,109:234,109:235,110:236,110:237,111:238,111:239,111:240,112:241,112:242,112:243,112:244,113:245,113:246,114:247,114:248,114:249" \
  --verbose
```

## Verify Existing Links

Check that all E5 stories are correctly linked to their features:

```bash
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "109:232,109:233,109:234,109:235,110:236,110:237,111:238,111:239,111:240,112:241,112:242,112:243,112:244,113:245,113:246,114:247,114:248,114:249" \
  --verify-only \
  --verbose
```

## Bulk Link from CSV/Text

If you have a file of links (one per line in `feature:story` format):

```bash
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "$(cat links.txt | tr '\n' ',' | sed 's/,$//')" \
  --verbose
```

## Retry with Custom Timeout

For slow networks or high server load:

```bash
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "109:232,109:233" \
  --timeout 60 \
  --max-retries 3 \
  --verbose
```

## Error Recovery

If some links failed, retry only those:

```bash
# Run with verbose to see which failed, then rerun with just those pairs
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "109:235" \
  --verbose
```

## Integration with Deployment Script

The linkage can be called from post-deployment workflows:

```bash
#!/bin/bash
# After deploying backlog from YAML

cd "$(git rev-parse --show-toplevel)"

# Link all stories to features from delivery.yaml
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "$(python3 << 'PYTHON'
import yaml
with open('projects/example/output/delivery.yaml') as f:
    data = yaml.safe_load(f)
links = []
for epic in data.get('epics', []):
    for feature in epic.get('features', []):
        for story in feature.get('stories', []):
            links.append(f"{feature['number']}:{story['number']}")
print(','.join(links))
PYTHON
)" \
  --verbose
```

## Troubleshooting

### "Could not resolve to an Issue"
Story or feature doesn't exist. Check the issue numbers:
```bash
gh issue view 109 --repo OWNER/REPO
```

### "duplicate sub-issues"
Story is already linked. Script skips these by default. Run verify-only to confirm:
```bash
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "109:232" \
  --verify-only
```

### Token permission errors
Refresh token scopes:
```bash
gh auth refresh --scopes repo
```

### Timeouts
Increase timeout for slow networks:
```bash
python3 $HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py \
  --repo OWNER/REPO \
  --links "..." \
  --timeout 120 \
  --max-retries 3
```

## Output Examples

### Successful Linkage
```
[1/4] Story #232 → Feature #109... ✓ linked
[2/4] Story #233 → Feature #109... ✓ linked
[3/4] Story #234 → Feature #109... ✓ linked
[4/4] Story #235 → Feature #109... ✓ linked

============================================================
Linkage Summary:
  ✓ Success:  4
  ⊘ Skipped: 0
  ✗ Failed:  0
============================================================
```

### With Duplicates Skipped
```
[1/2] Story #232 → Feature #109... ⊘ duplicate sub-issues (already linked)
[2/2] Story #233 → Feature #109... ✓ linked

============================================================
Linkage Summary:
  ✓ Success:  1
  ⊘ Skipped: 1
  ✗ Failed:  0
============================================================
```

### Verification Mode
```
[1/3] Story #232 → Feature #109... ✓ verified (parent=109)
[2/3] Story #233 → Feature #109... ✓ verified (parent=109)
[3/3] Story #236 → Feature #110... ✗ no parent set

============================================================
Verification Summary:
  ✓ Success:  2
  ⊘ Skipped: 0
  ✗ Failed:  1
============================================================
```

## See Also

- [SKILL.md](SKILL.md) - Complete documentation
- [Script Source](tools/link_stories_to_features.py)
