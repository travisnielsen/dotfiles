#!/usr/bin/env python3
"""
Production Backlog Deployment Tool
Deploys an explicitly selected delivery manifest to an existing GitHub Project.

Usage:
  python3 deploy_backlog_complete.py --owner OWNER --repo REPO --project 1 --source-yaml DELIVERY

Parameters:
  --owner: GitHub owner (user or org)
  --repo: GitHub repository name
  --project: Existing project number (must exist in the repository)
    --source-yaml: Project-scoped delivery manifest
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from dataclasses import dataclass

import yaml

# ============================================================================
# Configuration
# ============================================================================

TOOLS_DIR = Path(__file__).resolve().parent

@dataclass
class DeploymentStats:
    epics: int = 0
    features: int = 0
    stories: int = 0
    issues_created: int = 0
    errors: List[str] = None

    def __post_init__(self):
        if self.errors is None:
            self.errors = []


@dataclass
class ExistingIssue:
    number: int
    node_id: str
    title: str
    body: str
    state: str
    created_at: str
    parent_node_id: Optional[str]
    sub_issue_count: int


def deployment_source_id(item: Dict[str, Any]) -> str:
    """Return the external source ID, falling back to the stable manifest ID."""
    return str(item.get("source_id") or item["id"])


def format_evidence(evidence: List[str]) -> str:
    """Format source evidence as a Markdown list."""
    return "\n".join(f"- {reference}" for reference in evidence) or "- N/A"


def format_test_ids(test_ids: List[str]) -> str:
    """Format individual linked test-case IDs as a Markdown list."""
    return "\n".join(f"- `{test_id}`" for test_id in test_ids) or "- N/A"


def format_source_metadata(item: Dict[str, Any]) -> str:
    """Format traceability and optional source metadata for an issue body."""
    lines = [
        f"- **Source ID**: {deployment_source_id(item)}",
        f"- **Manifest ID**: {item['id']}",
    ]
    for key, label in (
        ("status", "Source Status"),
        ("due_date", "Source Due Date"),
        ("category", "Source Category"),
        ("notes", "Source Notes"),
    ):
        value = item.get(key)
        if value:
            normalized = " ".join(str(value).split())
            lines.append(f"- **{label}**: {normalized}")
    return "\n".join(lines)

# ============================================================================
# GitHub API Wrapper
# ============================================================================

class GitHubDeployer:
    def __init__(
        self,
        owner: str,
        repo: str,
        project_number: int,
        source_yaml: Path,
        scope: str = "features-and-stories",
        ignore_closed_issues: bool = False,
    ):
        self.owner = owner
        self.repo = repo
        self.repo_full = f"{owner}/{repo}"
        self.project_number = project_number
        self.source_yaml = source_yaml
        self.scope = scope
        self.ignore_closed_issues = ignore_closed_issues
        try:
            self.source_reference = source_yaml.resolve().relative_to(Path.cwd()).as_posix()
        except ValueError:
            self.source_reference = source_yaml.as_posix()
        self.stats = DeploymentStats()
        self._issues_indexed = False
        self._issues_by_title: Dict[str, List[ExistingIssue]] = {}
        self._issues_by_source_id: Dict[str, List[ExistingIssue]] = {}
        self._verify_auth()
        self._verify_project()
        self._index_existing_issues()

    def _run_gh(self, cmd: List[str], check: bool = True) -> tuple[int, str]:
        """Run gh CLI command. Returns (returncode, stdout)"""
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"ERROR: {result.stderr}", file=sys.stderr)
        return result.returncode, result.stdout.strip()

    def _verify_auth(self):
        """Verify GitHub authentication."""
        rc, _ = self._run_gh(["gh", "auth", "status"], check=False)
        if rc != 0:
            print("ERROR: GitHub authentication failed. Run: gh auth login", file=sys.stderr)
            sys.exit(1)

    def _verify_project(self):
        """Verify the project exists and fetch repo node_id for GraphQL mutations."""
        print(f"\n[Verify] Checking for existing project #{self.project_number}...")

        # Get repo node_id (required for createIssue GraphQL mutation)
        query = "query($owner:String!,$repo:String!){ repository(owner:$owner,name:$repo){ id } }"
        cmd = ["gh", "api", "graphql", "-f", f"query={query}",
               "-f", f"owner={self.owner}", "-f", f"repo={self.repo}",
               "--jq", ".data.repository.id"]
        rc, output = self._run_gh(cmd, check=False)
        if rc != 0:
            print(f"ERROR: Repository {self.repo_full} not found or not accessible.", file=sys.stderr)
            sys.exit(1)
        self.repo_node_id = output.strip()

                # Verify an owner-level Project exists. User and organization Project
                # numbers are independent from repository ownership.
        query = """
query($owner:String!, $number:Int!) {
    repositoryOwner(login:$owner) {
        __typename
        ... on User { projectV2(number:$number) { id title url } }
        ... on Organization { projectV2(number:$number) { id title url } }
    }
}
"""
        cmd = ["gh", "api", "graphql",
               "-f", f"query={query}",
               "-f", f"owner={self.owner}",
               "-F", f"number={self.project_number}"]

        rc, output = self._run_gh(cmd, check=False)
        if rc != 0:
            print(f"ERROR: Project #{self.project_number} not found in {self.repo_full}", file=sys.stderr)
            print(f"Tip: Use 'gh project list --owner {self.owner}' to see available projects", file=sys.stderr)
            sys.exit(1)

        # Parse project name from response
        try:
            data = json.loads(output)
            repository_owner = (data.get("data", {}).get("repositoryOwner") or {})
            project = repository_owner.get("projectV2")
            if not project:
                print(f"ERROR: Project #{self.project_number} not found for owner {self.owner}", file=sys.stderr)
                sys.exit(1)
            self.project_owner_kind = str(repository_owner.get("__typename") or "owner").lower()
            self.project_id = project["id"]
            project_name = project.get("title", f"Project #{self.project_number}")
            print(f"✓ Project found: #{self.project_number} - {project_name} ({self.project_owner_kind}-owned)")
        except (json.JSONDecodeError, KeyError):
            print(f"ERROR: Could not parse project information", file=sys.stderr)
            sys.exit(1)

    @staticmethod
    def _normalize_title(title: str) -> str:
        return " ".join(title.strip().lower().split())

    @staticmethod
    def _extract_source_id(body: str) -> Optional[str]:
        if not body:
            return None
        # Matches lines like:
        # - **Source ID**: E1-F1-S1
        # - Source ID: E1-F1
        m = re.search(r"source\s*id\*{0,2}\s*:\s*(.+?)\s*$", body, re.IGNORECASE | re.MULTILINE)
        return m.group(1).strip() if m else None

    def _index_existing_issues(self):
        """Build in-memory indexes for dedupe and reuse (source ID and title)."""
        # Use gh issue list JSON output for broad compatibility across repos.
        rc, out = self._run_gh([
            "gh", "issue", "list",
            "--repo", self.repo_full,
            "--state", "all",
            "--limit", "1000",
            "--json", "id,number,title,body,state,createdAt",
        ], check=False)
        if rc != 0:
            print("⚠ Unable to index existing issues; duplicate prevention will be limited.", file=sys.stderr)
            return

        try:
            nodes = json.loads(out)
        except (KeyError, json.JSONDecodeError):
            print("⚠ Failed to parse existing issue index; duplicate prevention will be limited.", file=sys.stderr)
            return

        self._issues_by_title = {}
        self._issues_by_source_id = {}

        for n in nodes:
            if self.ignore_closed_issues and n.get("state") == "CLOSED":
                continue
            issue = ExistingIssue(
                number=n["number"],
                node_id=n["id"],
                title=n.get("title") or "",
                body=n.get("body") or "",
                state=n.get("state") or "OPEN",
                created_at=n.get("createdAt") or "",
                parent_node_id=None,
                sub_issue_count=0,
            )
            key = self._normalize_title(issue.title)
            self._issues_by_title.setdefault(key, []).append(issue)

            source_id = self._extract_source_id(issue.body)
            if source_id:
                self._issues_by_source_id.setdefault(source_id, []).append(issue)

        self._issues_indexed = True
        indexed_count = sum(len(issues) for issues in self._issues_by_title.values())
        print(f"✓ Indexed {indexed_count} existing issues for idempotent deploy")

    def _issue_rank(self, issue: ExistingIssue, issue_type: str) -> Tuple[int, int, str]:
        """Lower tuple is better. Prefers hierarchy-linked, open, then oldest."""
        if issue_type == "story":
            hierarchy_penalty = 0 if issue.parent_node_id else 1
        else:
            hierarchy_penalty = 0 if issue.sub_issue_count > 0 else 1

        open_penalty = 0 if issue.state == "OPEN" else 1
        return (hierarchy_penalty, open_penalty, issue.created_at)

    def _pick_canonical_issue(
        self,
        source_id: Optional[str],
        title: str,
        issue_type: str,
    ) -> Optional[ExistingIssue]:
        candidates: List[ExistingIssue] = []

        if source_id and source_id in self._issues_by_source_id:
            candidates.extend(self._issues_by_source_id[source_id])

        title_key = self._normalize_title(title)
        if title_key in self._issues_by_title:
            candidates.extend(self._issues_by_title[title_key])

        if not candidates:
            return None

        # De-duplicate by issue number
        uniq = {c.number: c for c in candidates}
        return sorted(uniq.values(), key=lambda c: self._issue_rank(c, issue_type))[0]

    def _ensure_issue_open(self, issue_number: int):
        self._run_gh(["gh", "issue", "reopen", str(issue_number), "--repo", self.repo_full], check=False)

    def _ensure_story_parent(self, story_node_id: str, parent_node_id: str):
        mutation = """
mutation($issueId:ID!, $subIssueId:ID!) {
  addSubIssue(input:{issueId:$issueId, subIssueId:$subIssueId, replaceParent:true}) {
    issue { number }
    subIssue { number }
  }
}
"""
        rc, _ = self._run_gh([
            "gh", "api", "graphql",
            "-f", f"query={mutation}",
            "-f", f"issueId={parent_node_id}",
            "-f", f"subIssueId={story_node_id}",
        ], check=False)
        if rc != 0:
            self.stats.errors.append("Failed to enforce story parent link via addSubIssue")


    # ====================================================================
    # Phase 1: DEPRECATED - Project Creation (Existing projects only)
    # ====================================================================

    def create_project(self, project_name: str) -> str:
        """DEPRECATED: Deployment uses existing projects only.

        This method is kept for backwards compatibility but should not be called.
        Project must already exist and be passed via --project parameter.
        """
        print("ERROR: Project creation is deprecated. Use an existing project instead.", file=sys.stderr)
        sys.exit(1)

        cmd = [
            "gh", "api",
            f"repos/{self.repo_full}/projects",
            "-X", "POST",
            "-f", f"name={project_name}",
            "-f", "body=6 Epics → 26 Features → 66 Stories = 92 total backlog items",
            "-f", "state=open",
            "--jq", ".id"
        ]

        rc, output = self._run_gh(cmd, check=False)
        if rc == 0:
            print(f"✓ Project created (ID: {output})")
            return output
        else:
            print(f"⚠ Project creation may have failed or project may already exist")
            # Try to fetch existing project
            rc, output = self._run_gh([
                "gh", "api",
                f"repos/{self.repo_full}/projects",
                "--jq", ".[0].id"
            ], check=False)
            if rc == 0:
                print(f"✓ Using existing project (ID: {output})")
                return output

    # ====================================================================
    # Phase 2–3: Create Issues
    # ====================================================================

    def create_issue(
        self,
        title: str,
        body: str,
        labels: List[str],
        source_id: Optional[str],
        issue_type: str,
        parent_node_id: str = None,
        dry_run: bool = False
    ) -> tuple[str, str]:
        """Create a GitHub issue via GraphQL. Returns (issue_number, node_id).

        Uses createIssue GraphQL mutation so parentIssueId can be passed at
        creation time — no separate addSubIssue mutation needed.
        """
        if dry_run:
            return ("0", "DRY_RUN_NODE_ID")

        # Idempotent guard: reuse canonical existing issue when present.
        existing = self._pick_canonical_issue(source_id=source_id, title=title, issue_type=issue_type)
        if existing:
            if existing.state != "OPEN":
                self._ensure_issue_open(existing.number)

            # Only enforce a parent change when the current parent is visible.
            # SAML-restricted tokens may hide an existing parent from API reads.
            if issue_type == "story" and parent_node_id and existing.parent_node_id and existing.parent_node_id != parent_node_id:
                self._ensure_story_parent(existing.node_id, parent_node_id)

            print(f"  ↺ Reusing existing {issue_type} issue #{existing.number}: {existing.title}")
            return str(existing.number), existing.node_id

        # Resolve label node_ids
        label_ids = self._resolve_label_ids(labels)

        # Build mutation variables
        vars_: dict = {
            "repositoryId": self.repo_node_id,
            "title": title,
            "body": body,
        }
        if label_ids:
            vars_["labelIds"] = label_ids
        if parent_node_id:
            vars_["parentIssueId"] = parent_node_id

        mutation = """
mutation($repositoryId:ID!, $title:String!, $body:String!,
         $labelIds:[ID!], $parentIssueId:ID) {
  createIssue(input:{
    repositoryId: $repositoryId,
    title: $title,
    body: $body,
    labelIds: $labelIds,
    parentIssueId: $parentIssueId
  }) {
    issue { number id }
  }
}
"""
        cmd = ["gh", "api", "graphql", "-f", f"query={mutation}"]
        for k, v in vars_.items():
            if isinstance(v, list):
                for item in v:
                    cmd += ["-f", f"{k}[]={item}"]
            else:
                cmd += ["-f", f"{k}={v}"]

        rc, output = self._run_gh(cmd, check=False)
        if rc == 0:
            try:
                data = json.loads(output)
                issue = data["data"]["createIssue"]["issue"]
                # Keep indexes hot during this run.
                created = ExistingIssue(
                    number=int(issue["number"]),
                    node_id=issue["id"],
                    title=title,
                    body=body,
                    state="OPEN",
                    created_at="9999-12-31T23:59:59Z",
                    parent_node_id=parent_node_id,
                    sub_issue_count=0,
                )
                tkey = self._normalize_title(title)
                self._issues_by_title.setdefault(tkey, []).append(created)
                if source_id:
                    self._issues_by_source_id.setdefault(source_id, []).append(created)
                return str(issue["number"]), issue["id"]
            except (KeyError, json.JSONDecodeError) as e:
                self.stats.errors.append(f"Failed to parse createIssue response for: {title} — {e}")
                return None, None
        else:
            self.stats.errors.append(f"Failed to create issue: {title}")
            return None, None

    def _resolve_label_ids(self, label_names: List[str]) -> List[str]:
        """Return node_ids for labels, creating any that don't exist."""
        if not hasattr(self, "_label_cache"):
            self._label_cache = {}
            query = "query($owner:String!,$repo:String!){ repository(owner:$owner,name:$repo){ labels(first:100){ nodes{ id name } } } }"
            rc, out = self._run_gh(["gh", "api", "graphql",
                                    "-f", f"query={query}",
                                    "-f", f"owner={self.owner}",
                                    "-f", f"repo={self.repo}"], check=False)
            if rc == 0:
                try:
                    for node in json.loads(out)["data"]["repository"]["labels"]["nodes"]:
                        self._label_cache[node["name"]] = node["id"]
                except (KeyError, json.JSONDecodeError):
                    pass

        ids = []
        for name in label_names:
            if name not in self._label_cache:
                # Create missing label
                color = "0075ca" if name.startswith("type:") else (
                    "e4e669" if name.startswith("layer:") else (
                    "d93f0b" if name.startswith("phase:") else "cccccc"))
                rc, out = self._run_gh([
                    "gh", "api", f"repos/{self.repo_full}/labels",
                    "-X", "POST", "-f", f"name={name}", "-f", f"color={color}"
                ], check=False)
                if rc == 0:
                    try:
                        node_id = json.loads(out).get("node_id")
                        if node_id:
                            self._label_cache[name] = node_id
                    except json.JSONDecodeError:
                        pass
            if name in self._label_cache:
                ids.append(self._label_cache[name])
        return ids

    # ====================================================================
    # Deploy
    # ====================================================================

    def deploy(self, dry_run: bool = False) -> bool:
        """Execute full deployment."""

        print("=" * 80)
        print("🚀 BACKLOG DEPLOYMENT TOOL")
        print("=" * 80)

        if dry_run:
            print("\n[DRY RUN MODE] — validating without creating issues")

        # Parse source YAML
        print(f"\n[0] Reading source: {self.source_yaml}")
        with self.source_yaml.open() as f:
            delivery = yaml.safe_load(f)

        # Count items
        epics = delivery.get('epics', [])
        features = [f for e in epics for f in e.get('features', [])]
        stories = [s for e in epics for f in e.get('features', []) for s in f.get('stories', [])]
        deploy_stories = self.scope == "features-and-stories"

        self.stats.epics = len(epics)
        self.stats.features = len(features)
        self.stats.stories = len(stories) if deploy_stories else 0

        print(f"\n📊 Inventory:")
        print(f"  Epics:    {self.stats.epics}")
        print(f"  Features: {self.stats.features}")
        print(f"  Stories:  {self.stats.stories}")
        print(f"  Total:    {self.stats.epics + self.stats.features + self.stats.stories}")
        print(f"  Scope:    {self.scope}")

        if dry_run:
            print("\n✓ DRY RUN VALIDATION PASSED")
            print("\nReview the preview, then rerun the same command without --dry-run to deploy.")
            return True

        # Deploy features first — collect node_ids for story parent linking
        print(f"\n[2] Creating {self.stats.features} Feature issues...")
        issue_map = {}          # source_id -> issue_number
        epic_map = {}           # source_id -> epic_id (for field setting)
        feature_node_ids = {}   # feature title (lower) -> node_id
        epic_id_to_title = {}   # epic_id -> epic title for field value lookup

        for epic in epics:
            print(f"\n📘 {epic['id']}: {epic['title']}")
            epic_id_to_title[epic['id']] = epic['title']

            for feature in epic.get('features', []):
                source_id = deployment_source_id(feature)
                manifest_id = feature['id']
                labels = [
                    "type:feature",
                    f"layer:{feature.get('layer', 'platform')}",
                ]
                if feature.get('service'):
                    labels.append(f"service:{feature['service']}")

                title = f"[Feature] {feature['title']}"
                body = f"""## Summary
{feature.get('summary', 'N/A')}

## Source
{format_source_metadata(feature)}
- **Epic**: {epic['title']}
- **Layer**: {feature.get('layer', 'N/A')}
- **Service**: {feature.get('service', 'N/A')}

## Evidence
{format_evidence(feature.get('evidence', []))}

## Test Cases
{format_test_ids(feature.get('test_ids', []))}

## References
See {self.source_reference} for the complete backlog hierarchy.
"""
                issue_num, node_id = self.create_issue(
                    title,
                    body,
                    labels,
                    source_id=source_id,
                    issue_type="feature",
                    dry_run=dry_run,
                )
                if issue_num:
                    issue_map[manifest_id] = issue_num
                    epic_map[manifest_id] = epic['id']
                    feature_node_ids[manifest_id] = node_id
                    print(f"  ✓ {source_id} → #{issue_num}")
                    self.stats.issues_created += 1

        if deploy_stories:
            print(f"\n[3] Creating {self.stats.stories} Story issues (with parent links)...")

            for epic in epics:
                for feature in epic.get('features', []):
                    parent_node_id = feature_node_ids.get(feature['id'])

                    for story in feature.get('stories', []):
                        source_id = deployment_source_id(story)
                        manifest_id = story['id']

                        labels = [
                            "type:story",
                            f"layer:{story.get('layer', feature.get('layer', 'platform'))}",
                        ]
                        if story.get('phase') is not None:
                            labels.append(f"phase:{story['phase']}")
                        if story.get('service') or feature.get('service'):
                            service = story.get('service') or feature.get('service')
                            labels.append(f"service:{service}")

                        acceptance_criteria = story.get('acceptance_criteria', [])
                        ac_list = "\n".join([f"- [ ] {ac}" for ac in acceptance_criteria])

                        title = f"[Story] {story['title']}"
                        body = f"""## User Story
{story.get('user_story', story.get('summary', 'N/A'))}

## Acceptance Criteria
{ac_list if ac_list else '- N/A'}

## Source
{format_source_metadata(story)}
- **Epic**: {epic['title']}
- **Feature**: {feature['title']}
- **Phase**: {story.get('phase', 'N/A')}

## Evidence
{format_evidence(story.get('evidence', []))}

## Test Cases
{format_test_ids(story.get('test_ids', []))}

## References
See {self.source_reference} for complete backlog hierarchy.
"""
                        issue_num, _ = self.create_issue(
                            title, body, labels,
                            source_id=source_id,
                            issue_type="story",
                            parent_node_id=parent_node_id,
                            dry_run=dry_run
                        )
                        if issue_num:
                            issue_map[manifest_id] = issue_num
                            epic_map[manifest_id] = epic['id']
                            parent_issue_num = issue_map.get(feature['id'], '?')
                            parent_marker = f" (parent: #{parent_issue_num})" if parent_node_id else " ⚠ no parent"
                            print(f"  ✓ {source_id} → #{issue_num}{parent_marker}")
                            self.stats.issues_created += 1

        # Phase 4: Add issues to project and set Epic field values
        if not dry_run:
            print(f"\n[4] Adding issues to project and setting Epic field values...")
            self._add_items_to_project_and_set_epic_fields(epics, issue_map, epic_map, dry_run)

        # Report
        print("\n" + "=" * 80)
        print("✅ DEPLOYMENT COMPLETE")
        print("=" * 80)
        print(f"\n📊 Summary:")
        print(f"  Repository: {self.repo_full}")
        print(f"  Issues created: {self.stats.issues_created}")
        print(f"  Features: {self.stats.features}")
        print(f"  Stories:  {self.stats.stories}")
        if deploy_stories:
            print(f"  Stories linked to parent Feature at creation time ✓")

        if self.stats.errors:
            print(f"\n⚠ Errors ({len(self.stats.errors)}):")
            for err in self.stats.errors:
                print(f"  - {err}")

        print(f"\n📍 Repository: https://github.com/{self.repo_full}")
        return True

    def _add_items_to_project_and_set_epic_fields(self, epics, issue_map, epic_map, dry_run: bool):
        """Phase 4: Add all issues to project and set Epic field values via GraphQL."""
        if dry_run:
            print("  [DRY RUN] Skipping project integration")
            return

        # Epic field setup is mandatory for successful deployment.
        if not self._ensure_epic_field_setup():
            self.stats.errors.append("Epic field setup failed: field must exist as single-select and validate before deployment can complete")
            print("  ✗ Epic field setup failed; aborting project integration")
            return

        # Get project ID and field information
        project_info = self._get_project_info()
        if not project_info:
            print("  ⚠ Could not retrieve project information")
            return

        project_id = project_info.get("project_id")
        epic_field_id = project_info.get("epic_field_id")
        epic_options = project_info.get("epic_options", {})  # epic_title -> option_id

        if not epic_field_id:
            self.stats.errors.append("Epic field was not found after setup")
            print("  ✗ Epic field not found in project after setup")
            return

        # Epic option labels use the title; the Epic ID is stored as the option description.
        epic_id_to_title = {}
        epic_id_to_option_name = {}
        for epic in epics:
            epic_id_to_title[epic['id']] = epic['title']
            epic_id_to_option_name[epic['id']] = epic['title']

        # Step 1: Add all issues to project
        print("    Adding issues to project...")
        added_count = 0
        issue_to_item_id = {}
        for source_id, issue_num in issue_map.items():
            issue_url = f"https://github.com/{self.owner}/{self.repo}/issues/{issue_num}"
            add_cmd = [
                "gh", "project", "item-add", str(self.project_number),
                "--owner", self.owner,
                "--url", issue_url,
                "--format", "json",
            ]
            rc, out = self._run_gh(add_cmd, check=False)
            if rc == 0:
                added_count += 1
                try:
                    issue_to_item_id[str(issue_num)] = json.loads(out)["id"]
                except (KeyError, json.JSONDecodeError, TypeError):
                    pass

        print(f"  ✓ Added {added_count} issues to project")

        # Step 2: Query project items to get their IDs and set Epic field values
        print("    Setting Epic field values...")
        field_set_count = self._set_epic_fields_on_items(
            project_id,
            epic_field_id,
            issue_map,
            epic_map,
            epic_id_to_option_name,
            epic_options,
            issue_to_item_id,
        )
        print(f"  ✓ Set Epic field on {field_set_count} items")
        expected = len(issue_map)
        if field_set_count != expected:
            self.stats.errors.append(
                f"Epic field assignment validation failed: expected {expected} items, updated {field_set_count}"
            )
            print(f"  ✗ Epic field validation failed: expected {expected}, updated {field_set_count}")

    def _ensure_epic_field_setup(self) -> bool:
        """Run mandatory Epic field setup/validation script. Returns True when successful."""
        script_path = TOOLS_DIR / "ensure_epic_field.py"
        cmd = [
            sys.executable,
            str(script_path),
            "--owner", self.owner,
            "--repo", self.repo,
            "--project", str(self.project_number),
            "--source-yaml", str(self.source_yaml),
        ]
        rc, out = self._run_gh(cmd, check=True)
        if out:
            for line in out.splitlines():
                print(f"    {line}")

        if rc != 0:
            return False
        return True

    def _get_project_info(self):
        """Query project for ID, Epic field, and available epic options."""
        query = """
query($projectId:ID!) {
    node(id:$projectId) {
        ... on ProjectV2 {
      id
      fields(first:20) {
        nodes {
          ... on ProjectV2SingleSelectField {
            id
            name
            options {
              id
              name
            }
          }
        }
      }
    }
  }
}
"""
        rc, out = self._run_gh([
            "gh", "api", "graphql",
            "-f", f"query={query}",
            "-f", f"projectId={self.project_id}",
        ], check=False)

        if rc != 0:
            return None

        try:
            data = json.loads(out)["data"]["node"]
            project_id = data["id"]

            epic_field_id = None
            epic_options = {}

            for field in data["fields"]["nodes"]:
                if field.get("name") == "Epic":
                    epic_field_id = field.get("id")
                    for option in field.get("options", []):
                        epic_options[option["name"]] = option["id"]
                    break

            return {
                "project_id": project_id,
                "epic_field_id": epic_field_id,
                "epic_options": epic_options
            }
        except (KeyError, json.JSONDecodeError):
            return None

    def _set_epic_fields_on_items(
        self,
        project_id,
        epic_field_id,
        issue_map,
        epic_map,
        epic_id_to_option_name,
        epic_options,
        issue_to_item_id,
    ):
        """Set Epic field value on all project items. Returns count of items updated."""
        # Query project items in pages (GitHub API enforces first <= 100)
        query = """
query($projectId:ID!, $after:String) {
  node(id:$projectId) {
    ... on ProjectV2 {
      items(first:100, after:$after) {
        nodes {
          id
          content {
            ... on Issue {
              number
            }
          }
        }
        pageInfo {
          hasNextPage
          endCursor
        }
      }
    }
  }
}
"""

        all_items = []
        after = None
        while True:
            cmd = [
                "gh", "api", "graphql",
                "-f", f"query={query}",
                "-f", f"projectId={project_id}",
            ]
            if after:
                cmd += ["-f", f"after={after}"]

            rc, out = self._run_gh(cmd, check=False)
            if rc != 0:
                self.stats.errors.append("Failed to query project items")
                return 0

            try:
                data = json.loads(out)
                items_conn = data.get("data", {}).get("node", {}).get("items", {})
                page_items = items_conn.get("nodes", [])
                all_items.extend(page_items)
                page_info = items_conn.get("pageInfo", {})
                if not page_info.get("hasNextPage"):
                    break
                after = page_info.get("endCursor")
            except (KeyError, json.JSONDecodeError, TypeError) as e:
                self.stats.errors.append(f"Failed to parse paged project items: {str(e)}")
                return 0

        # Build issue_number -> project_item_id map
        try:
            for item in all_items:
                if item.get("content", {}).get("number"):
                    issue_number = item["content"]["number"]
                    issue_to_item_id[str(issue_number)] = item["id"]
        except (KeyError, json.JSONDecodeError, TypeError) as e:
            self.stats.errors.append(f"Failed to parse project items: {str(e)}")
            return 0

        # Update mutation for setting single-select field value
        mutation = """
mutation($projectId:ID!, $itemId:ID!, $fieldId:ID!, $optionId:String!) {
  updateProjectV2ItemFieldValue(input: {projectId:$projectId, itemId:$itemId, fieldId:$fieldId, value:{singleSelectOptionId:$optionId}}) {
    projectV2Item {
      id
    }
  }
}
"""

        # Set Epic field on each issue
        field_set_count = 0
        for source_id, issue_num in issue_map.items():
            epic_id = epic_map.get(source_id)
            if not epic_id:
                continue

            option_name = epic_id_to_option_name.get(epic_id)
            option_id = epic_options.get(option_name)

            if not option_id:
                self.stats.errors.append(f"No option found for epic '{option_name}'")
                continue

            item_id = issue_to_item_id.get(str(issue_num))
            if not item_id:
                continue  # Issue not yet added to project

            # Call mutation to set field value
            rc, _ = self._run_gh([
                "gh", "api", "graphql",
                "-f", f"query={mutation}",
                "-f", f"projectId={project_id}",
                "-f", f"itemId={item_id}",
                "-f", f"fieldId={epic_field_id}",
                "-f", f"optionId={option_id}",
            ], check=False)

            if rc == 0:
                field_set_count += 1

        return field_set_count


# ============================================================================
# Main Execution
# ============================================================================

def main():
    """Main entry point for deployment."""
    parser = argparse.ArgumentParser(
        description="Deploy a delivery manifest to an existing GitHub Project with automatic Epic field assignment"
    )
    parser.add_argument(
        "--owner",
        required=True,
        help="GitHub owner (user or org)"
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="GitHub repository name"
    )
    parser.add_argument(
        "--project",
        type=int,
        required=True,
        help="Existing project number (must exist in the repository)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without creating issues"
    )
    parser.add_argument(
        "--source-yaml",
        type=Path,
        required=True,
        help="Delivery manifest path, relative to the current workspace or absolute"
    )
    parser.add_argument(
        "--scope",
        choices=("features", "features-and-stories"),
        default="features-and-stories",
        help="Deploy only Feature issues or both Features and Stories"
    )
    parser.add_argument(
        "--ignore-closed-issues",
        action="store_true",
        help="Leave closed issues untouched and create fresh issues instead of reopening them"
    )

    args = parser.parse_args()
    if not args.source_yaml.is_file():
        parser.error(f"Source YAML not found: {args.source_yaml}")

    # Create deployer and run deployment
    deployer = GitHubDeployer(
        owner=args.owner,
        repo=args.repo,
        project_number=args.project,
        source_yaml=args.source_yaml,
        scope=args.scope,
        ignore_closed_issues=args.ignore_closed_issues,
    )

    deployer.deploy(dry_run=args.dry_run)

    # Print summary
    stats = deployer.stats
    print(f"\nSummary:")
    print(f"  Epics: {stats.epics}")
    print(f"  Features: {stats.features}")
    print(f"  Stories: {stats.stories}")
    print(f"  Issues Created: {stats.issues_created}")

    if stats.errors:
        print(f"\n⚠ Errors ({len(stats.errors)}):")
        for error in stats.errors:
            print(f"  - {error}")
        sys.exit(1)
    else:
        print("\nDry run successful (no remote changes)." if args.dry_run else "\n✅ Deployment successful!")
        sys.exit(0)


if __name__ == "__main__":
    main()
