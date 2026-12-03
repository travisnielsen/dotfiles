---
name: link-stories-to-features
description: Verify, repair, or reassign existing GitHub Feature and Story parent-child relationships with guarded GraphQL sub-issue linking
---

# Skill: Link Stories to Features

Link user stories (child issues) to their parent feature issues using GitHub's GraphQL `addSubIssue` mutation.

## Overview

This skill establishes parent-child relationships between GitHub issues, enabling hierarchical organization where:
- **Parent**: Feature issue (e.g., `[Feature] E5-E5-F1`)
- **Child**: Story issue (e.g., `[Story] E5-E5-F1-E5-E5-F1-S1`)

## When to Use

- After creating issues from backlog YAML if parent links were not set during creation
- When restructuring issue hierarchy post-deployment
- When bulk-assigning orphaned stories to their features
- When verifying or repairing existing parent-child links

## Installed Resources and Safety

Run the installed tool at
`$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py`
from the user's workspace. Always collect the target `OWNER/REPO` and exact
Feature:Story pairs; example issue numbers are illustrative, not defaults.
First run with `--verify-only`, show existing and proposed parents, and obtain
confirmation before rerunning without `--verify-only`. Reassignment replaces the
existing parent. Verify every requested pair after writing.

## How It Works

### GraphQL Mutation: `addSubIssue`

```graphql
mutation($issueId:ID!, $subIssueId:ID!) {
  addSubIssue(input:{issueId:$issueId, subIssueId:$subIssueId, replaceParent:true}) {
    issue { number }
    subIssue { number }
  }
}
```

**Parameters**:
- `issueId`: GraphQL node ID of the parent feature issue
- `subIssueId`: GraphQL node ID of the child story issue
- `replaceParent:true`: Allows reassigning a story to a different parent if it already has one

### Execution Flow

1. **Resolve Issue Numbers → Node IDs**
   ```bash
   gh issue view <number> --repo <owner>/<repo> --json id
   ```

2. **Execute Mutation**
   ```bash
   gh api graphql -f query='...' -f issueId='<parent_id>' -f subIssueId='<story_id>'
   ```

3. **Verify Link Created**
   ```graphql
   query($num: Int!) {
     repository(owner:"...", name:"...") {
       issueOrPullRequest(number:$num) {
         ... on Issue {
           number
           parent { ... on Issue { number } }
         }
       }
     }
   }
   ```

## Error Handling

| Error | Cause | Resolution |
|-------|-------|-----------|
| "duplicate sub-issues" | Story already linked to this feature | Skip (idempotent) |
| "Could not resolve to an Issue" | Issue doesn't exist | Verify issue numbers |
| "NOT_FOUND" | Issue deleted or token lacks permissions | Check auth scopes |
| Timeout (124) | Network timeout | Retry with backoff |

## Prerequisites

- GitHub CLI (`gh`) with GraphQL support
- Token with `repo` scope (`gh auth refresh --scopes repo`)
- Parent feature issues must exist in repository
- Story issues must exist in repository

## Implementation

Use the provided script: [link_stories_to_features.py](tools/link_stories_to_features.py)

### Basic Usage

```bash
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" \
  --repo owner/repo \
  --links "109:232,109:233,110:236" \
  --verbose
```

### Parameters

```
--repo OWNER/REPO               Required. GitHub repository in owner/repo format
--links "PARENT:CHILD,..."      Required. Comma-separated feature:story pairs
--verify-only                   (Optional) Verify existing links without creating new ones
--skip-duplicates               (Optional) Skip stories already linked (default: true)
--verbose                       (Optional) Print detailed progress output
--timeout SECONDS               (Optional) Timeout per mutation (default: 40)
--max-retries N                 (Optional) Retry failed mutations (default: 2)
```

### Examples

**Link a single story to a feature:**
```bash
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" --repo OWNER/REPO --links "109:232"
```

**Link multiple stories from one feature:**
```bash
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" --repo OWNER/REPO --links "109:232,109:233,109:234,109:235"
```

**Link all E5 stories to their features (18 total):**
```bash
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" --repo OWNER/REPO \
  --links "109:232,109:233,109:234,109:235,110:236,110:237,111:238,111:239,111:240,112:241,112:242,112:243,112:244,113:245,113:246,114:247,114:248,114:249" \
  --verbose
```

**Verify all links exist without creating new ones:**
```bash
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" --repo OWNER/REPO \
  --links "109:232,109:233" \
  --verify-only
```

## Output Format

```
✓ Story #232 → Feature #109
✓ Story #233 → Feature #109
✗ Story #236 → Feature #110: duplicate sub-issues (already linked)
⏱ Story #241 → Feature #112: timeout (will retry)

Summary: 2 linked, 1 skipped, 1 timeout
Verification: 18/18 parents confirmed
```

## Verification

After linking, verify all parent-child relationships:

```bash
# Query single story parent
gh issue view <number> --repo owner/repo --json body | grep -i "parent"

# Bulk verify via GraphQL (see script output)
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" --repo owner/repo --links "..." --verify-only
```

## Notes

- **Idempotent**: Safe to re-run; duplicate links are detected and skipped
- **Transient Failures**: Timeouts and transient errors are retried automatically
- **Permission Requirements**: User must have write access to the repository
- **Rate Limits**: GitHub API rate limits apply; script includes backoff for rate limiting
- **Bulk Operations**: For 100+ links, consider batching to avoid rate limits

## Troubleshooting

**Issue: "Field 'linkIssue' doesn't exist"**
- Use `addSubIssue` mutation, not `linkIssue`

**Issue: "duplicate sub-issues"**
- Story is already linked to this feature
- Use `--skip-duplicates` (default) or `--verify-only` to check existing links

**Issue: Token permission errors**
- Refresh scopes: `gh auth refresh --scopes repo`
- Verify token has `repo` scope (not just `read:repo`)

**Issue: Issues not found**
- Verify issue numbers exist: `gh issue view <number> --repo owner/repo`
- Check repository owner and name are correct

## References

- [GitHub GraphQL API: addSubIssue](https://docs.github.com/en/graphql/reference/mutations#addsubissue)
- [GitHub Issue Hierarchy](https://docs.github.com/en/issues/tracking-your-work-with-issues/about-issues#working-with-issues)
- [GitHub CLI GraphQL Support](https://cli.github.com/manual/gh_api)
