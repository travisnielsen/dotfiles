#!/usr/bin/env python3
"""Preview or delete deployment-managed issues from an existing GitHub Project.

The command is non-destructive unless both ``--execute`` and the exact
target-bound ``--confirm`` value are supplied. Project items are filtered to
the requested repository and must carry deployment traceability markers.
"""

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple


SOURCE_RE = re.compile(r"^\s*-?\s*\*{0,2}Source ID\*{0,2}:\s*\S+", re.IGNORECASE | re.MULTILINE)
MANIFEST_RE = re.compile(r"^\s*-?\s*\*{0,2}Manifest ID\*{0,2}:\s*\S+", re.IGNORECASE | re.MULTILINE)
BACKLOG_LABELS = {"type:epic", "type:feature", "type:story"}


@dataclass(frozen=True)
class BacklogIssue:
    project_item_id: str
    issue_id: str
    number: int
    title: str
    url: str
    body: str
    labels: Tuple[str, ...]
    parent_id: Optional[str]


def run_gh(command: List[str]) -> Tuple[int, str, str]:
    result = subprocess.run(command, capture_output=True, text=True)
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def graphql(query: str, variables: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    command = ["gh", "api", "graphql", "-f", f"query={query}"]
    for name, value in (variables or {}).items():
        flag = "-F" if isinstance(value, int) else "-f"
        command.extend([flag, f"{name}={value}"])
    return_code, output, error = run_gh(command)
    if return_code != 0:
        raise RuntimeError(error or output or "GitHub GraphQL request failed")
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GitHub returned invalid JSON: {exc}") from exc
    if payload.get("errors"):
        raise RuntimeError(json.dumps(payload["errors"], sort_keys=True))
    return payload.get("data", {})


def resolve_project(owner: str, number: int) -> Dict[str, str]:
    query = """
query($owner:String!, $number:Int!) {
  repositoryOwner(login:$owner) {
    __typename
    ... on User { projectV2(number:$number) { id title url } }
    ... on Organization { projectV2(number:$number) { id title url } }
  }
}
"""
    data = graphql(query, {"owner": owner, "number": number})
    repository_owner = data.get("repositoryOwner") or {}
    project = repository_owner.get("projectV2")
    if not project:
        raise RuntimeError(f"Project #{number} was not found for owner {owner}")
    owner_kind = str(repository_owner.get("__typename") or "owner").lower()
    return {**project, "owner_kind": owner_kind}


def list_project_items(project_id: str) -> List[Dict[str, Any]]:
    query = """
query($projectId:ID!, $after:String) {
  node(id:$projectId) {
    ... on ProjectV2 {
      items(first:100, after:$after) {
        nodes {
          id
          content {
            ... on Issue {
              id number title url body
              repository { nameWithOwner }
              labels(first:50) { nodes { name } }
              parent { id }
            }
          }
        }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""
    items: List[Dict[str, Any]] = []
    after = None
    while True:
        variables: Dict[str, Any] = {"projectId": project_id}
        if after:
            variables["after"] = after
        data = graphql(query, variables)
        connection = ((data.get("node") or {}).get("items") or {})
        items.extend(connection.get("nodes") or [])
        page_info = connection.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            return items
        after = page_info.get("endCursor")


def is_deployment_managed(body: str, labels: Iterable[str]) -> bool:
    label_set = set(labels)
    return bool(MANIFEST_RE.search(body)) or bool(SOURCE_RE.search(body) and label_set & BACKLOG_LABELS)


def select_backlog_issues(items: Iterable[Dict[str, Any]], repository: str) -> List[BacklogIssue]:
    selected = []
    for item in items:
        content = item.get("content") or {}
        if (content.get("repository") or {}).get("nameWithOwner", "").casefold() != repository.casefold():
            continue
        labels = tuple(node["name"] for node in (content.get("labels") or {}).get("nodes", []) if node)
        body = content.get("body") or ""
        if not is_deployment_managed(body, labels):
            continue
        selected.append(BacklogIssue(
            project_item_id=item["id"],
            issue_id=content["id"],
            number=content["number"],
            title=content.get("title") or "",
            url=content.get("url") or "",
            body=body,
            labels=labels,
            parent_id=(content.get("parent") or {}).get("id"),
        ))
    return sorted(selected, key=lambda issue: (issue.parent_id is None, issue.number))


def delete_issue(issue_id: str) -> None:
    mutation = """
mutation($issueId:ID!) {
  deleteIssue(input:{issueId:$issueId}) { clientMutationId }
}
"""
    graphql(mutation, {"issueId": issue_id})


def confirmation_value(owner: str, repository: str, project_number: int) -> str:
    return f"DELETE {owner}/{repository} PROJECT {project_number}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True, help="GitHub user or organization owning the Project")
    parser.add_argument("--repo", required=True, help="Repository containing the backlog issues")
    parser.add_argument("--project", required=True, type=int, help="Existing GitHub Project number")
    parser.add_argument("--execute", action="store_true", help="Delete the previewed repository issues")
    parser.add_argument("--confirm", help="Exact target-bound confirmation required with --execute")
    args = parser.parse_args()

    repository = f"{args.owner}/{args.repo}"
    expected_confirmation = confirmation_value(args.owner, args.repo, args.project)
    if args.execute and args.confirm != expected_confirmation:
        print(f"ERROR: --execute requires --confirm {expected_confirmation!r}", file=sys.stderr)
        return 2

    try:
        return_code, _, _ = run_gh(["gh", "auth", "status"])
        if return_code != 0:
            raise RuntimeError("GitHub CLI authentication failed; run 'gh auth status'")
        project = resolve_project(args.owner, args.project)
        selected = select_backlog_issues(list_project_items(project["id"]), repository)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    mode = "DELETE" if args.execute else "PREVIEW"
    print(f"[{mode}] Project: {project['title']} ({project['url']}, {project['owner_kind']}-owned)")
    print(f"[{mode}] Repository: {repository}")
    print(f"[{mode}] Deployment-managed issues: {len(selected)}")
    for issue in selected:
        relationship = "story/child" if issue.parent_id else "feature/root"
        print(f"  #{issue.number} [{relationship}] {issue.title} {issue.url}")

    if not args.execute:
        print(f"No changes made. To delete exactly this target, add --execute --confirm {expected_confirmation!r}")
        return 0

    failures = []
    for issue in selected:
        try:
            delete_issue(issue.issue_id)
            print(f"  deleted #{issue.number}")
        except RuntimeError as exc:
            failures.append(f"#{issue.number}: {exc}")

    remaining = select_backlog_issues(list_project_items(project["id"]), repository)
    if remaining:
        failures.append(f"post-delete verification found {len(remaining)} deployment-managed issues")
    if failures:
        for failure in failures:
            print(f"ERROR: {failure}", file=sys.stderr)
        return 1
    print(f"Deleted and verified {len(selected)} deployment-managed issues")
    return 0


if __name__ == "__main__":
    sys.exit(main())