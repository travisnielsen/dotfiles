#!/usr/bin/env python3
"""
Link user stories to feature issues using GitHub GraphQL addSubIssue mutation.

This script establishes parent-child relationships between feature and story issues
in a GitHub repository, enabling hierarchical organization of backlog items.

Usage:
    python3 link_stories_to_features.py \\
        --repo owner/repo \\
        --links "109:232,109:233,110:236" \\
        [--verify-only] [--verbose]

Examples:
    # Link single story to feature
    python3 link_stories_to_features.py --repo OWNER/REPO --links "109:232"

    # Link multiple stories
    python3 link_stories_to_features.py --repo OWNER/REPO \\
        --links "109:232,109:233,109:234,109:235" --verbose

    # Verify existing links
    python3 link_stories_to_features.py --repo OWNER/REPO \\
        --links "109:232,109:233" --verify-only
"""

import argparse
import json
import re
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import List, Tuple, Optional


@dataclass
class LinkResult:
    """Result of a single story-to-feature link operation."""
    feature_num: int
    story_num: int
    success: bool
    message: str = ""
    parent_confirmed: bool = False


class StoryFeatureLinkage:
    """Manages linking of stories to features via GitHub GraphQL."""

    MUTATION = """
mutation($issueId:ID!, $subIssueId:ID!) {
  addSubIssue(input:{issueId:$issueId, subIssueId:$subIssueId, replaceParent:true}) {
    issue { number }
    subIssue { number }
  }
}
"""

    def __init__(
        self,
        repo: str,
        timeout: int = 40,
        max_retries: int = 2,
        verbose: bool = False,
        skip_duplicates: bool = True,
    ):
        """
        Initialize linkage handler.

        Args:
            repo: Repository in owner/repo format
            timeout: Timeout per GraphQL operation (seconds)
            max_retries: Number of retries for failed operations
            verbose: Print detailed progress
            skip_duplicates: Skip stories already linked (idempotent)
        """
        if "/" not in repo:
            raise ValueError(f"Invalid repo format: {repo}. Expected: owner/repo")

        self.owner, self.name = repo.split("/", 1)
        self.repo = repo
        self.timeout = timeout
        self.max_retries = max_retries
        self.verbose = verbose
        self.skip_duplicates = skip_duplicates

    def _run_gh(
        self, cmd: List[str], timeout: Optional[int] = None, check: bool = True
    ) -> Tuple[int, str, str]:
        """
        Run a GitHub CLI command.

        Args:
            cmd: Command and arguments
            timeout: Timeout in seconds (default: self.timeout)
            check: Raise error if return code != 0

        Returns:
            (return_code, stdout, stderr)
        """
        timeout = timeout or self.timeout
        try:
            p = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout, check=False
            )
            return p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired:
            return 124, "", "timeout"

    def _get_issue_id(self, issue_num: int) -> Optional[str]:
        """
        Resolve issue number to GraphQL node ID.

        Args:
            issue_num: GitHub issue number

        Returns:
            GraphQL node ID or None if not found
        """
        rc, out, err = self._run_gh(
            [
                "gh",
                "issue",
                "view",
                str(issue_num),
                "--repo",
                self.repo,
                "--json",
                "id",
            ]
        )
        if rc != 0:
            if self.verbose:
                print(f"  [error] Could not fetch issue #{issue_num}: {err.strip()}")
            return None

        try:
            data = json.loads(out)
            return data.get("id")
        except json.JSONDecodeError:
            if self.verbose:
                print(f"  [error] Invalid JSON response for issue #{issue_num}")
            return None

    def _add_sub_issue(
        self, parent_id: str, story_id: str, parent_num: int, story_num: int
    ) -> LinkResult:
        """
        Add story as sub-issue to feature (with retries).

        Args:
            parent_id: GraphQL node ID of feature
            story_id: GraphQL node ID of story
            parent_num: Issue number of feature (for reporting)
            story_num: Issue number of story (for reporting)

        Returns:
            LinkResult with success status and details
        """
        for attempt in range(1, self.max_retries + 1):
            rc, out, err = self._run_gh(
                [
                    "gh",
                    "api",
                    "graphql",
                    "-f",
                    f"query={self.MUTATION}",
                    "-f",
                    f"issueId={parent_id}",
                    "-f",
                    f"subIssueId={story_id}",
                ],
                timeout=self.timeout,
            )

            if rc == 0:
                try:
                    data = json.loads(out)
                    if data.get("data", {}).get("addSubIssue"):
                        return LinkResult(
                            feature_num=parent_num,
                            story_num=story_num,
                            success=True,
                            message="linked",
                        )
                    # Check for error details
                    errors = data.get("errors", [])
                    if errors:
                        error_msg = errors[0].get("message", "unknown error")
                        if "duplicate sub-issues" in error_msg:
                            return LinkResult(
                                feature_num=parent_num,
                                story_num=story_num,
                                success=not self.skip_duplicates,
                                message="duplicate sub-issues (already linked)",
                            )
                        return LinkResult(
                            feature_num=parent_num,
                            story_num=story_num,
                            success=False,
                            message=error_msg,
                        )
                except json.JSONDecodeError:
                    pass

            # Handle specific error conditions
            error_text = err + out
            if "Could not resolve to an Issue" in error_text or "NOT_FOUND" in error_text:
                return LinkResult(
                    feature_num=parent_num,
                    story_num=story_num,
                    success=False,
                    message="issue not found (may be deleted)",
                )

            if rc == 124:  # Timeout
                if attempt < self.max_retries:
                    if self.verbose:
                        print(f"  [retry {attempt}] timeout, retrying...")
                    time.sleep(0.5)
                    continue
                return LinkResult(
                    feature_num=parent_num,
                    story_num=story_num,
                    success=False,
                    message=f"timeout after {self.max_retries} retries",
                )

            # Other errors - brief backoff then retry
            if attempt < self.max_retries:
                time.sleep(0.3)
                continue

            return LinkResult(
                feature_num=parent_num,
                story_num=story_num,
                success=False,
                message=error_text[:100] if error_text else "unknown error",
            )

        # Should not reach here
        return LinkResult(
            feature_num=parent_num,
            story_num=story_num,
            success=False,
            message="max retries exceeded",
        )

    def _verify_parent(self, story_num: int) -> Optional[int]:
        """
        Verify story's parent and return parent issue number.

        Args:
            story_num: Story issue number

        Returns:
            Parent issue number or None if no parent
        """
        query = f"""{{
  repository(owner:"{self.owner}", name:"{self.name}") {{
    issueOrPullRequest(number:{story_num}) {{
      ... on Issue {{
        number
        parent {{
          ... on Issue {{
            number
          }}
        }}
      }}
    }}
  }}
}}"""
        rc, out, err = self._run_gh(
            ["gh", "api", "graphql", "-f", f"query={query}"], timeout=self.timeout
        )

        if rc != 0:
            return None

        try:
            data = json.loads(out)
            issue = data.get("data", {}).get("repository", {}).get("issueOrPullRequest", {})
            parent = issue.get("parent")
            if parent:
                return parent.get("number")
        except json.JSONDecodeError:
            pass

        return None

    def link_stories(
        self, links: List[Tuple[int, int]], verify_only: bool = False
    ) -> Tuple[int, int, int, List[LinkResult]]:
        """
        Link stories to features.

        Args:
            links: List of (feature_num, story_num) tuples
            verify_only: Only verify existing links, don't create new ones

        Returns:
            (success_count, skip_count, error_count, all_results)
        """
        results = []
        success_count = 0
        skip_count = 0
        error_count = 0

        if self.verbose:
            print(f"\n{'='*60}")
            print(f"Linking {len(links)} stories to features in {self.repo}")
            print(f"{'='*60}\n")

        for idx, (feature_num, story_num) in enumerate(links, start=1):
            if self.verbose:
                print(f"[{idx}/{len(links)}] Story #{story_num} → Feature #{feature_num}...", end=" ", flush=True)
            else:
                print(f"[{idx}/{len(links)}]", end=" ", flush=True)

            # Get issue IDs
            feature_id = self._get_issue_id(feature_num)
            story_id = self._get_issue_id(story_num)

            if not feature_id or not story_id:
                result = LinkResult(
                    feature_num=feature_num,
                    story_num=story_num,
                    success=False,
                    message="could not resolve issue IDs",
                )
                results.append(result)
                error_count += 1
                print(f"✗ {result.message}")
                continue

            if verify_only:
                # Just check if parent is already set
                parent_num = self._verify_parent(story_num)
                if parent_num == feature_num:
                    result = LinkResult(
                        feature_num=feature_num,
                        story_num=story_num,
                        success=True,
                        message="verified",
                        parent_confirmed=True,
                    )
                    success_count += 1
                    print(f"✓ verified (parent={parent_num})")
                elif parent_num:
                    result = LinkResult(
                        feature_num=feature_num,
                        story_num=story_num,
                        success=False,
                        message=f"wrong parent (has #{parent_num}, expected #{feature_num})",
                    )
                    error_count += 1
                    print(f"✗ wrong parent (has #{parent_num})")
                else:
                    result = LinkResult(
                        feature_num=feature_num,
                        story_num=story_num,
                        success=False,
                        message="no parent set",
                    )
                    error_count += 1
                    print(f"✗ no parent set")
                results.append(result)
                continue

            # Attempt to link
            result = self._add_sub_issue(feature_id, story_id, feature_num, story_num)
            results.append(result)

            if result.success:
                if result.message == "duplicate sub-issues (already linked)":
                    skip_count += 1
                    print(f"⊘ {result.message}")
                else:
                    success_count += 1
                    print(f"✓ {result.message}")
            else:
                error_count += 1
                print(f"✗ {result.message}")

        # Print summary
        print(f"\n{'='*60}")
        if verify_only:
            print(f"Verification Summary:")
        else:
            print(f"Linkage Summary:")
        print(f"  ✓ Success:  {success_count}")
        print(f"  ⊘ Skipped: {skip_count}")
        print(f"  ✗ Failed:  {error_count}")
        print(f"{'='*60}\n")

        return success_count, skip_count, error_count, results

    def verify_all(self, links: List[Tuple[int, int]]) -> Tuple[int, int]:
        """
        Verify all parent-child relationships are correctly set.

        Args:
            links: List of (feature_num, story_num) tuples expected

        Returns:
            (confirmed_count, failed_count)
        """
        if self.verbose:
            print(f"\nVerifying {len(links)} parent-child relationships...\n")

        confirmed = 0
        failed = 0

        for feature_num, story_num in links:
            parent_num = self._verify_parent(story_num)
            if parent_num == feature_num:
                confirmed += 1
                if self.verbose:
                    print(f"✓ #{story_num} → #{feature_num}")
            else:
                failed += 1
                if self.verbose:
                    print(f"✗ #{story_num}: expected parent #{feature_num}, got {parent_num}")

        if self.verbose:
            print(f"\nVerification: {confirmed}/{len(links)} confirmed, {failed} failed\n")

        return confirmed, failed


def parse_links(links_str: str) -> List[Tuple[int, int]]:
    """
    Parse comma-separated feature:story link string.

    Args:
        links_str: String like "109:232,109:233,110:236"

    Returns:
        List of (feature_num, story_num) tuples

    Raises:
        ValueError: If format is invalid
    """
    links = []
    for pair in links_str.split(","):
        pair = pair.strip()
        if ":" not in pair:
            raise ValueError(f"Invalid link format: {pair}. Expected: feature:story")
        try:
            feature_num, story_num = pair.split(":", 1)
            links.append((int(feature_num.strip()), int(story_num.strip())))
        except ValueError as e:
            raise ValueError(f"Invalid numbers in link {pair}: {e}")
    return links


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Link user stories to feature issues in GitHub"
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="GitHub repository (owner/repo format)",
    )
    parser.add_argument(
        "--links",
        required=True,
        help="Comma-separated feature:story pairs (e.g., '109:232,109:233,110:236')",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Only verify existing links, don't create new ones",
    )
    parser.add_argument(
        "--skip-duplicates",
        action="store_true",
        default=True,
        help="Skip stories already linked to feature (default: true)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=40,
        help="Timeout per GraphQL operation in seconds (default: 40)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        help="Number of retries for failed operations (default: 2)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print detailed progress output",
    )

    args = parser.parse_args()

    try:
        links = parse_links(args.links)
    except ValueError as e:
        print(f"Error parsing links: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        linker = StoryFeatureLinkage(
            repo=args.repo,
            timeout=args.timeout,
            max_retries=args.max_retries,
            verbose=args.verbose,
            skip_duplicates=args.skip_duplicates,
        )
    except ValueError as e:
        print(f"Error initializing linker: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        success, skipped, errors, results = linker.link_stories(
            links, verify_only=args.verify_only
        )

        # Final verification if not verify-only mode
        if not args.verify_only and success > 0:
            if args.verbose:
                print("Running final verification...\n")
            confirmed, failed = linker.verify_all(links)
            if failed > 0:
                print(f"Warning: {failed} links failed verification", file=sys.stderr)
                sys.exit(1)

        # Exit with error if any failed
        if errors > 0:
            sys.exit(1)

    except KeyboardInterrupt:
        print("\nInterrupted by user", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
