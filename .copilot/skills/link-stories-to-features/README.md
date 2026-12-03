# Link Stories to Features Skill

Establish parent-child relationships between GitHub issues using the `addSubIssue` GraphQL mutation.

## Quick Start

Verify explicitly selected Feature:Story pairs before proposing repairs:

```bash
python3 "$HOME/.copilot/skills/link-stories-to-features/tools/link_stories_to_features.py" \
  --repo OWNER/REPO \
  --links "109:232,109:233" \
  --verify-only --verbose
```

Replace the example target and issue numbers. Show current/proposed parents and
obtain user confirmation before rerunning without `--verify-only`.

## Files

- **SKILL.md** - Comprehensive documentation of the mutation and workflow
- **tools/link_stories_to_features.py** - Reusable Python script for creating links
- **README.md** - This file

## Key Features

- ✅ Idempotent linking (safe to re-run)
- ✅ Duplicate detection and skipping
- ✅ Automatic retry with exponential backoff
- ✅ Detailed error reporting
- ✅ Parent verification
- ✅ Verbose progress output
- ✅ Verify-only mode for testing

## GraphQL Mutation

The skill uses the `addSubIssue` mutation:

```graphql
mutation($issueId:ID!, $subIssueId:ID!) {
  addSubIssue(input:{issueId:$issueId, subIssueId:$subIssueId, replaceParent:true}) {
    issue { number }
    subIssue { number }
  }
}
```

This mutation:
- Adds a story as a sub-issue (child) to a feature (parent)
- Uses `replaceParent:true` to allow reassigning to different parents
- Is idempotent with duplicate detection

## Requirements

- GitHub CLI (`gh`) installed and authenticated
- Repository token with `repo` scope
- Parent feature issues must exist
- Story issues must exist

## See Also

- [SKILL.md](SKILL.md) - Detailed documentation
- [Link Stories to Features Script](tools/link_stories_to_features.py) - Source code
