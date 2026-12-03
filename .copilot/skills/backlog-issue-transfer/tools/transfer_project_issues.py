#!/usr/bin/env python3
"""Plan and execute staged GitHub issue transfers with metadata restoration."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


SOURCE_RE = re.compile(r"^\s*-?\s*\*{0,2}Source ID\*{0,2}:\s*\S+", re.IGNORECASE | re.MULTILINE)
MANIFEST_RE = re.compile(r"^\s*-?\s*\*{0,2}Manifest ID\*{0,2}:\s*\S+", re.IGNORECASE | re.MULTILINE)
BACKLOG_LABELS = {"type:epic", "type:feature", "type:story"}
STATE_VERSION = 1
BACKUP_VERSION = 1
WRITABLE_PROJECT_DATA_TYPES = {"TEXT", "NUMBER", "DATE", "SINGLE_SELECT", "ITERATION"}


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def run(command: Sequence[str], input_text: Optional[str] = None) -> Tuple[int, str, str]:
    result = subprocess.run(command, capture_output=True, text=True, input=input_text)
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def gh_json(command: Sequence[str]) -> Any:
    return_code, output, error = run(command)
    if return_code != 0:
        raise RuntimeError(error or output or f"Command failed: {' '.join(command)}")
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GitHub returned invalid JSON: {exc}") from exc


def gh_paginated(endpoint: str, headers: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    command = ["gh", "api", endpoint, "--paginate"]
    for header in headers or []:
        command.extend(["-H", header])
    return_code, output, error = run(command)
    if return_code != 0:
        raise RuntimeError(error or output or f"GitHub pagination failed for {endpoint}")
    decoder = json.JSONDecoder()
    pages = []
    position = 0
    while position < len(output):
        while position < len(output) and output[position].isspace():
            position += 1
        if position == len(output):
            break
        page, position = decoder.raw_decode(output, position)
        pages.append(page)
    return [item for page in pages for item in page]


def graphql(query: str, variables: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    request = json.dumps({"query": query, "variables": variables or {}})
    return_code, output, error = run(["gh", "api", "graphql", "--input", "-"], request)
    if return_code != 0:
        raise RuntimeError(error or output or "GitHub GraphQL request failed")
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"GitHub returned invalid JSON: {exc}") from exc
    if payload.get("errors"):
        raise RuntimeError(json.dumps(payload["errors"], sort_keys=True))
    return payload.get("data", {})


def parse_repo(value: str) -> Tuple[str, str]:
    parts = value.split("/")
    if len(parts) != 2 or not all(parts):
        raise ValueError(f"Repository must use OWNER/REPO form: {value!r}")
    return parts[0], parts[1]


def managed_issue(body: str, labels: Iterable[str]) -> bool:
    label_set = set(labels)
    return bool(MANIFEST_RE.search(body)) or bool(SOURCE_RE.search(body) and label_set & BACKLOG_LABELS)


def confirmation(action: str, state: Dict[str, Any], count: Optional[int] = None) -> str:
    base = (
        f"{action} {state['source']} TO {state['target']} "
        f"PROJECT {state['project']['owner']}#{state['project']['number']}"
    )
    return f"{base} COUNT {count}" if count is not None else base


def milestone_key(milestone: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    return milestone["title"].casefold(), milestone.get("due_on")


def atomic_write(path: Path, value: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temporary = Path(handle.name)
    temporary.replace(path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_state(path: Path) -> Dict[str, Any]:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"State file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"State file is invalid JSON: {exc}") from exc
    if state.get("schema") != STATE_VERSION:
        raise RuntimeError(f"Unsupported state schema: {state.get('schema')!r}")
    return state


def repository_info(repository: str) -> Dict[str, Any]:
    payload = gh_json(["gh", "api", f"repos/{repository}"])
    permissions = payload.get("permissions") or {}
    return {
        "id": payload["node_id"],
        "name_with_owner": payload["full_name"],
        "has_issues": payload["has_issues"],
        "archived": payload["archived"],
        "permissions": permissions,
    }


def resolve_project(owner: str, number: int) -> Dict[str, Any]:
    query = """
query($owner:String!, $number:Int!) {
  repositoryOwner(login:$owner) {
    __typename
    ... on User { projectV2(number:$number) { id title url closed viewerCanUpdate } }
    ... on Organization { projectV2(number:$number) { id title url closed viewerCanUpdate } }
  }
}
"""
    data = graphql(query, {"owner": owner, "number": number})
    owner_node = data.get("repositoryOwner") or {}
    project = owner_node.get("projectV2")
    if not project:
        raise RuntimeError(f"Project #{number} was not found for {owner}")
    return {**project, "owner": owner, "number": number, "owner_type": owner_node.get("__typename")}


def list_project_items(project_id: str) -> List[Dict[str, Any]]:
    query = """
query($projectId:ID!, $after:String) {
  node(id:$projectId) {
    ... on ProjectV2 {
      items(first:100, after:$after) {
        nodes {
          id
          fieldValues(first:100) {
            nodes {
              ... on ProjectV2ItemFieldSingleSelectValue {
                __typename name optionId
                field { ... on ProjectV2FieldCommon { id name dataType } }
              }
              ... on ProjectV2ItemFieldTextValue {
                __typename text
                field { ... on ProjectV2FieldCommon { id name dataType } }
              }
              ... on ProjectV2ItemFieldNumberValue {
                __typename number
                field { ... on ProjectV2FieldCommon { id name dataType } }
              }
              ... on ProjectV2ItemFieldDateValue {
                __typename date
                field { ... on ProjectV2FieldCommon { id name dataType } }
              }
              ... on ProjectV2ItemFieldIterationValue {
                __typename title iterationId
                field { ... on ProjectV2FieldCommon { id name dataType } }
              }
            }
          }
          content {
            ... on Issue {
              id number title url body state
              repository { nameWithOwner }
              labels(first:100) { nodes { name color description } }
              assignees(first:100) { nodes { login } }
              milestone { title description dueOn state }
              parent { id number repository { nameWithOwner } }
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
        variables = {"projectId": project_id}
        if after:
            variables["after"] = after
        data = graphql(query, variables)
        connection = ((data.get("node") or {}).get("items") or {})
        items.extend(connection.get("nodes") or [])
        page_info = connection.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            return items
        after = page_info.get("endCursor")


def normalize_field_values(nodes: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    values = []
    value_keys = {
        "ProjectV2ItemFieldSingleSelectValue": ("optionId", "name"),
        "ProjectV2ItemFieldTextValue": ("text",),
        "ProjectV2ItemFieldNumberValue": ("number",),
        "ProjectV2ItemFieldDateValue": ("date",),
        "ProjectV2ItemFieldIterationValue": ("iterationId", "title"),
    }
    for node in nodes:
        typename = node.get("__typename")
        field = node.get("field") or {}
        if (
            typename not in value_keys
            or not field.get("id")
            or field.get("dataType") not in WRITABLE_PROJECT_DATA_TYPES
        ):
            continue
        value = {
            "type": typename,
            "field_id": field["id"],
            "field_name": field.get("name"),
            "data_type": field.get("dataType"),
        }
        for key in value_keys[typename]:
            value[key] = node.get(key)
        values.append(value)
    return values


def select_issues(
    items: Iterable[Dict[str, Any]],
    source: str,
    include_all: bool,
) -> List[Dict[str, Any]]:
    selected = []
    for item in items:
        issue = item.get("content") or {}
        repository = (issue.get("repository") or {}).get("nameWithOwner", "")
        if repository.casefold() != source.casefold():
            continue
        labels = [node for node in (issue.get("labels") or {}).get("nodes", []) if node]
        label_names = [node["name"] for node in labels]
        if not include_all and not managed_issue(issue.get("body") or "", label_names):
            continue
        milestone = issue.get("milestone")
        selected.append(
            {
                "id": issue["id"],
                "original_number": issue["number"],
                "original_url": issue["url"],
                "title": issue["title"],
                "state": issue["state"],
                "labels": labels,
                "assignees": [
                    node["login"] for node in (issue.get("assignees") or {}).get("nodes", []) if node
                ],
                "milestone": (
                    {
                        "title": milestone["title"],
                        "description": milestone.get("description") or "",
                        "due_on": milestone.get("dueOn"),
                        "state": str(milestone.get("state") or "OPEN").lower(),
                    }
                    if milestone
                    else None
                ),
                "parent_id": (issue.get("parent") or {}).get("id"),
                "project_item_id": item["id"],
                "field_values": normalize_field_values((item.get("fieldValues") or {}).get("nodes", [])),
                "transfer": {"status": "pending"},
            }
        )
    return sorted(selected, key=lambda issue: issue["original_number"])


def transfer_groups(issues: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    selected_ids = {issue["id"] for issue in issues}
    by_id = {issue["id"]: issue for issue in issues}
    children_by_parent: Dict[str, List[Dict[str, Any]]] = {}
    for issue in issues:
        parent_id = issue.get("parent_id")
        if parent_id in selected_ids:
            children_by_parent.setdefault(parent_id, []).append(issue)
    roots = [issue for issue in issues if issue.get("parent_id") not in selected_ids]
    groups = []

    def visit(issue: Dict[str, Any], group: List[Dict[str, Any]], visited: Set[str]) -> None:
        if issue["id"] in visited:
            return
        visited.add(issue["id"])
        group.append(issue)
        for child in children_by_parent.get(issue["id"], []):
            visit(child, group, visited)

    visited: Set[str] = set()
    for root in roots:
        group: List[Dict[str, Any]] = []
        visit(root, group, visited)
        groups.append(group)
    for issue_id, issue in by_id.items():
        if issue_id not in visited:
            group = []
            visit(issue, group, visited)
            groups.append(group)
    return groups


def unique_metadata(issues: Iterable[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    labels: Dict[str, Dict[str, Any]] = {}
    milestones: Dict[Tuple[str, Optional[str]], Dict[str, Any]] = {}
    for issue in issues:
        for label in issue["labels"]:
            labels.setdefault(label["name"].casefold(), label)
        milestone = issue.get("milestone")
        if milestone:
            milestones.setdefault(milestone_key(milestone), milestone)
    return (
        sorted(labels.values(), key=lambda value: value["name"].casefold()),
        sorted(milestones.values(), key=lambda value: value["title"].casefold()),
    )


def validate_plan_inputs(source: Dict[str, Any], target: Dict[str, Any], project: Dict[str, Any]) -> None:
    source_owner, _ = parse_repo(source["name_with_owner"])
    target_owner, _ = parse_repo(target["name_with_owner"])
    if source_owner.casefold() != target_owner.casefold():
        raise RuntimeError("GitHub only transfers issues between repositories with the same owner")
    for role, repository in (("source", source), ("target", target)):
        if repository["archived"]:
            raise RuntimeError(f"The {role} repository is archived")
        if not repository["has_issues"]:
            raise RuntimeError(f"Issues are disabled in the {role} repository")
        if not (repository["permissions"].get("push") or repository["permissions"].get("maintain") or repository["permissions"].get("admin")):
            raise RuntimeError(f"Write access is required for the {role} repository")
    if project["closed"]:
        raise RuntimeError("The Project is closed")
    if not project["viewerCanUpdate"]:
        raise RuntimeError("Update access is required for the Project")


def command_plan(args: argparse.Namespace) -> int:
    source_owner, _ = parse_repo(args.source)
    target_owner, _ = parse_repo(args.target)
    if source_owner.casefold() != target_owner.casefold():
        raise RuntimeError("Source and target repositories must have the same owner")
    source = repository_info(args.source)
    target = repository_info(args.target)
    project = resolve_project(args.project_owner, args.project)
    validate_plan_inputs(source, target, project)
    issues = select_issues(list_project_items(project["id"]), args.source, args.include_all_project_issues)
    if not issues:
        raise RuntimeError("No matching source-repository issues were found in the Project")
    closed = [issue for issue in issues if issue["state"] != "OPEN"]
    if closed:
        if not args.skip_closed:
            numbers = ", ".join(f"#{issue['original_number']}" for issue in closed)
            raise RuntimeError(
                f"GitHub only transfers open issues; selected closed issues: {numbers}. "
                "Use --skip-closed to exclude and record them."
            )
        issues = [issue for issue in issues if issue["state"] == "OPEN"]
        if not issues:
            raise RuntimeError("No open issues remain after --skip-closed")
    labels, milestones = unique_metadata(issues)
    state = {
        "schema": STATE_VERSION,
        "created_at": now(),
        "updated_at": now(),
        "source": source["name_with_owner"],
        "target": target["name_with_owner"],
        "project": project,
        "selection": {
            "include_all_project_issues": args.include_all_project_issues,
            "skip_closed": args.skip_closed,
            "skipped_closed": [
                {
                    "id": issue["id"],
                    "number": issue["original_number"],
                    "title": issue["title"],
                    "url": issue["original_url"],
                }
                for issue in closed
            ],
        },
        "metadata": {"labels": labels, "milestones": milestones, "prepared": False},
        "issues": issues,
        "events": [{"at": now(), "action": "plan", "count": len(issues)}],
    }
    atomic_write(args.state, state)
    groups = transfer_groups(issues)
    pilot = groups[0]
    print(f"[PLAN] Project: {project['title']} ({project['url']})")
    print(f"[PLAN] Source: {state['source']}")
    print(f"[PLAN] Target: {state['target']}")
    print(f"[PLAN] Selected issues: {len(issues)} in {len(groups)} transfer groups")
    print(f"[PLAN] Labels: {len(labels)}; milestones: {len(milestones)}")
    print(f"[PLAN] Suggested pilot: {', '.join('#' + str(item['original_number']) for item in pilot)}")
    print(f"[PLAN] State: {args.state}")
    print("No changes made to GitHub.")
    return 0


def backup_issue(state: Dict[str, Any], issue: Dict[str, Any]) -> Dict[str, Any]:
    number = issue["original_number"]
    source = state["source"]
    issue_record = gh_json(["gh", "api", f"repos/{source}/issues/{number}"])
    if issue_record.get("pull_request"):
        raise RuntimeError(f"#{number} unexpectedly resolved to a pull request")
    if issue_record.get("node_id") != issue["id"]:
        raise RuntimeError(f"#{number} node ID changed after planning")
    comments = gh_paginated(f"repos/{source}/issues/{number}/comments?per_page=100")
    timeline = gh_paginated(
        f"repos/{source}/issues/{number}/timeline?per_page=100",
        ["Accept: application/vnd.github+json"],
    )
    issue_reactions = gh_paginated(
        f"repos/{source}/issues/{number}/reactions?per_page=100",
        ["Accept: application/vnd.github+json"],
    )
    comment_reactions = {}
    for comment in comments:
        reactions = gh_paginated(
            f"repos/{source}/issues/comments/{comment['id']}/reactions?per_page=100",
            ["Accept: application/vnd.github+json"],
        )
        comment_reactions[str(comment["id"])] = reactions
    return {
        "schema": BACKUP_VERSION,
        "exported_at": now(),
        "source": source,
        "checkpoint": issue,
        "issue": issue_record,
        "comments": comments,
        "timeline": timeline,
        "reactions": {
            "issue": issue_reactions,
            "comments": comment_reactions,
        },
    }


def backup_output(args: argparse.Namespace, state: Dict[str, Any]) -> Path:
    if args.output:
        return args.output.expanduser().resolve()
    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return (args.state.parent / f"{args.state.stem}-backup-{timestamp}").resolve()


def command_backup(args: argparse.Namespace) -> int:
    state = load_state(args.state)
    output = backup_output(args, state)
    if output.exists():
        raise RuntimeError(f"Backup destination already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{output.name}-", dir=output.parent))
    try:
        issues_directory = temporary / "issues"
        issues_directory.mkdir()
        files = []
        inventory = []
        for index, issue in enumerate(state["issues"], start=1):
            if issue.get("transfer", {}).get("status") == "transferred":
                raise RuntimeError(
                    f"#{issue['original_number']} is already transferred; backup must run before transfer"
                )
            artifact = backup_issue(state, issue)
            relative_path = Path("issues") / f"{issue['original_number']:06d}.json"
            artifact_path = temporary / relative_path
            atomic_write(artifact_path, artifact)
            checksum = sha256_file(artifact_path)
            files.append({"path": relative_path.as_posix(), "sha256": checksum})
            inventory.append(
                {
                    "id": issue["id"],
                    "number": issue["original_number"],
                    "url": issue["original_url"],
                    "path": relative_path.as_posix(),
                    "comments": len(artifact["comments"]),
                    "timeline_events": len(artifact["timeline"]),
                    "issue_reactions": len(artifact["reactions"]["issue"]),
                    "comment_reactions": sum(
                        len(reactions) for reactions in artifact["reactions"]["comments"].values()
                    ),
                }
            )
            print(f"[BACKUP] {index}/{len(state['issues'])} exported #{issue['original_number']}")
        manifest = {
            "schema": BACKUP_VERSION,
            "created_at": now(),
            "source": state["source"],
            "target": state["target"],
            "project": state["project"],
            "issue_count": len(state["issues"]),
            "inventory": inventory,
            "files": files,
        }
        atomic_write(temporary / "manifest.json", manifest)
        temporary.replace(output)
    except BaseException:
        shutil.rmtree(temporary)
        raise
    manifest_checksum = sha256_file(output / "manifest.json")
    state["backup"] = {
        "path": str(output),
        "created_at": manifest["created_at"],
        "issue_count": manifest["issue_count"],
        "manifest_sha256": manifest_checksum,
        "verified": False,
    }
    state["events"].append(
        {"at": now(), "action": "backup", "path": str(output), "count": len(state["issues"])}
    )
    state["updated_at"] = now()
    atomic_write(args.state, state)
    print(f"Backup created: {output}")
    print(f"Manifest SHA-256: {manifest_checksum}")
    print("Run backup-verify before relying on this backup.")
    return 0


def resolve_backup_path(args: argparse.Namespace, state: Dict[str, Any]) -> Path:
    if args.backup:
        return args.backup.expanduser().resolve()
    recorded = (state.get("backup") or {}).get("path")
    if not recorded:
        raise RuntimeError("No backup path was provided or recorded in the checkpoint")
    return Path(recorded).expanduser().resolve()


def verified_artifact_path(backup: Path, relative_path: str) -> Path:
    candidate = (backup / relative_path).resolve()
    try:
        candidate.relative_to(backup.resolve())
    except ValueError as exc:
        raise RuntimeError(f"Backup manifest contains an unsafe path: {relative_path}") from exc
    return candidate


def verify_backup(backup: Path, state: Dict[str, Any]) -> List[str]:
    failures = []
    manifest_path = backup / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [f"missing manifest: {manifest_path}"]
    except json.JSONDecodeError as exc:
        return [f"invalid manifest JSON: {exc}"]
    recorded_backup = state.get("backup") or {}
    recorded_checksum = recorded_backup.get("manifest_sha256")
    if (
        recorded_checksum
        and Path(recorded_backup.get("path", "")).expanduser().resolve() == backup.resolve()
        and sha256_file(manifest_path) != recorded_checksum
    ):
        failures.append("manifest checksum does not match the checkpoint")
    if manifest.get("schema") != BACKUP_VERSION:
        failures.append(f"unsupported backup schema: {manifest.get('schema')!r}")
    if str(manifest.get("source", "")).casefold() != state["source"].casefold():
        failures.append("manifest source does not match checkpoint")
    if manifest.get("project", {}).get("id") != state["project"]["id"]:
        failures.append("manifest Project does not match checkpoint")
    expected_by_id = {issue["id"]: issue for issue in state["issues"]}
    inventory = manifest.get("inventory") or []
    if manifest.get("issue_count") != len(expected_by_id) or len(inventory) != len(expected_by_id):
        failures.append("backup issue count does not match checkpoint")
    inventory_ids = {item.get("id") for item in inventory}
    if inventory_ids != set(expected_by_id):
        failures.append("backup issue identities do not match checkpoint")
    file_entries = manifest.get("files") or []
    if {entry.get("path") for entry in file_entries} != {item.get("path") for item in inventory}:
        failures.append("manifest file list does not match inventory")
    for entry in file_entries:
        relative_path = entry.get("path")
        if not isinstance(relative_path, str):
            failures.append("manifest contains a file without a path")
            continue
        try:
            artifact_path = verified_artifact_path(backup, relative_path)
        except RuntimeError as exc:
            failures.append(str(exc))
            continue
        if not artifact_path.is_file():
            failures.append(f"missing artifact: {relative_path}")
            continue
        if sha256_file(artifact_path) != entry.get("sha256"):
            failures.append(f"checksum mismatch: {relative_path}")
            continue
        try:
            artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            failures.append(f"invalid artifact JSON {relative_path}: {exc}")
            continue
        issue_id = (artifact.get("checkpoint") or {}).get("id")
        expected = expected_by_id.get(issue_id)
        if not expected:
            failures.append(f"unexpected issue identity in {relative_path}")
            continue
        issue_record = artifact.get("issue") or {}
        if issue_record.get("node_id") != issue_id:
            failures.append(f"issue node ID mismatch in {relative_path}")
        if issue_record.get("number") != expected["original_number"]:
            failures.append(f"issue number mismatch in {relative_path}")
        if not isinstance(artifact.get("comments"), list):
            failures.append(f"comments are missing in {relative_path}")
        if not isinstance(artifact.get("timeline"), list):
            failures.append(f"timeline is missing in {relative_path}")
        reactions = artifact.get("reactions") or {}
        if not isinstance(reactions.get("issue"), list) or not isinstance(reactions.get("comments"), dict):
            failures.append(f"reactions are incomplete in {relative_path}")
    return failures


def command_backup_verify(args: argparse.Namespace) -> int:
    state = load_state(args.state)
    backup = resolve_backup_path(args, state)
    failures = verify_backup(backup, state)
    print(f"[BACKUP-VERIFY] Backup: {backup}")
    print(f"[BACKUP-VERIFY] Expected issues: {len(state['issues'])}")
    print(f"[BACKUP-VERIFY] Failures: {len(failures)}")
    for failure in failures:
        print(f"ERROR: {failure}", file=sys.stderr)
    if not failures:
        manifest_checksum = sha256_file(backup / "manifest.json")
        state["backup"] = {
            **(state.get("backup") or {}),
            "path": str(backup),
            "manifest_sha256": manifest_checksum,
            "verified": True,
            "verified_at": now(),
        }
        state["events"].append({"at": now(), "action": "backup-verify", "path": str(backup)})
        state["updated_at"] = now()
        atomic_write(args.state, state)
        print(f"Backup verified. Manifest SHA-256: {manifest_checksum}")
    return 1 if failures else 0


def list_repo_metadata(repository: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    labels = gh_paginated(f"repos/{repository}/labels?per_page=100")
    milestones = gh_paginated(f"repos/{repository}/milestones?state=all&per_page=100")
    normalized_milestones = [
        {
            "title": value["title"],
            "description": value.get("description") or "",
            "due_on": value.get("due_on"),
            "state": value["state"],
        }
        for value in milestones
    ]
    return labels, normalized_milestones


def metadata_diff(state: Dict[str, Any]) -> Dict[str, Any]:
    target_labels, target_milestones = list_repo_metadata(state["target"])
    labels_by_name = {label["name"].casefold(): label for label in target_labels}
    milestones_by_title: Dict[str, List[Dict[str, Any]]] = {}
    for milestone in target_milestones:
        milestones_by_title.setdefault(milestone["title"].casefold(), []).append(milestone)
    missing_labels = [
        label for label in state["metadata"]["labels"] if label["name"].casefold() not in labels_by_name
    ]
    label_differences = []
    for label in state["metadata"]["labels"]:
        existing = labels_by_name.get(label["name"].casefold())
        if existing and (
            existing.get("color", "").casefold() != label.get("color", "").casefold()
            or (existing.get("description") or "") != (label.get("description") or "")
        ):
            label_differences.append({"source": label, "target": existing})
    missing_milestones = []
    milestone_conflicts = []
    for milestone in state["metadata"]["milestones"]:
        candidates = milestones_by_title.get(milestone["title"].casefold(), [])
        if any(milestone_key(candidate) == milestone_key(milestone) for candidate in candidates):
            continue
        if candidates:
            milestone_conflicts.append({"source": milestone, "target": candidates})
        else:
            missing_milestones.append(milestone)
    return {
        "missing_labels": missing_labels,
        "label_differences": label_differences,
        "missing_milestones": missing_milestones,
        "milestone_conflicts": milestone_conflicts,
    }


def create_label(repository: str, label: Dict[str, Any]) -> None:
    command = [
        "gh", "api", "-X", "POST", f"repos/{repository}/labels",
        "-f", f"name={label['name']}",
        "-f", f"color={label['color']}",
    ]
    if label.get("description"):
        command.extend(["-f", f"description={label['description']}"])
    gh_json(command)


def create_milestone(repository: str, milestone: Dict[str, Any]) -> None:
    payload = {
        "title": milestone["title"],
        "description": milestone.get("description") or "",
        "state": milestone.get("state") or "open",
    }
    if milestone.get("due_on"):
        payload["due_on"] = milestone["due_on"]
    return_code, output, error = run(
        ["gh", "api", "-X", "POST", f"repos/{repository}/milestones", "--input", "-"],
        json.dumps(payload),
    )
    if return_code != 0:
        raise RuntimeError(error or output or f"Failed to create milestone {milestone['title']!r}")


def command_prepare(args: argparse.Namespace) -> int:
    state = load_state(args.state)
    diff = metadata_diff(state)
    print(f"[PREPARE] Target: {state['target']}")
    print(f"[PREPARE] Missing labels: {len(diff['missing_labels'])}")
    print(f"[PREPARE] Existing labels with different presentation: {len(diff['label_differences'])}")
    print(f"[PREPARE] Missing milestones: {len(diff['missing_milestones'])}")
    print(f"[PREPARE] Milestone conflicts: {len(diff['milestone_conflicts'])}")
    for label in diff["missing_labels"]:
        print(f"  create label: {label['name']}")
    for milestone in diff["missing_milestones"]:
        print(f"  create milestone: {milestone['title']} ({milestone.get('due_on') or 'no due date'})")
    for conflict in diff["milestone_conflicts"]:
        print(f"ERROR: milestone title conflict: {conflict['source']['title']}", file=sys.stderr)
    if diff["milestone_conflicts"]:
        return 1
    expected = confirmation("PREPARE", state)
    if not args.execute:
        print(f"No changes made. To prepare this target, add --execute --confirm {expected!r}")
        return 0
    if args.confirm != expected:
        print(f"ERROR: --execute requires --confirm {expected!r}", file=sys.stderr)
        return 2
    for label in diff["missing_labels"]:
        create_label(state["target"], label)
        print(f"  created label: {label['name']}")
    for milestone in diff["missing_milestones"]:
        create_milestone(state["target"], milestone)
        print(f"  created milestone: {milestone['title']}")
    remaining = metadata_diff(state)
    if remaining["missing_labels"] or remaining["missing_milestones"] or remaining["milestone_conflicts"]:
        raise RuntimeError("Target metadata verification failed after preparation")
    state["metadata"]["prepared"] = True
    state["metadata"]["prepared_at"] = now()
    state["metadata"]["label_differences"] = remaining["label_differences"]
    state["updated_at"] = now()
    state["events"].append({"at": now(), "action": "prepare"})
    atomic_write(args.state, state)
    print("Target metadata prepared and verified.")
    return 0


def issue_location(issue_id: str) -> Dict[str, Any]:
    query = """
query($id:ID!) {
  node(id:$id) {
    ... on Issue {
      id number title url state
      repository { nameWithOwner }
      parent { id }
      labels(first:100) { nodes { name } }
      assignees(first:100) { nodes { login } }
      milestone { title dueOn }
    }
  }
}
"""
    node = (graphql(query, {"id": issue_id}).get("node") or {})
    if not node:
        raise RuntimeError(f"Issue node no longer exists: {issue_id}")
    return node


def current_issue_id(issue: Dict[str, Any]) -> str:
    return issue.get("transfer", {}).get("new_id") or issue["id"]


def wait_for_issue_location(issue_id: str, attempts: int = 15) -> Dict[str, Any]:
    last_error = None
    for attempt in range(attempts):
        try:
            return issue_location(issue_id)
        except RuntimeError as exc:
            last_error = exc
            if attempt < attempts - 1:
                time.sleep(2)
    raise RuntimeError(f"Issue node did not become consistent after transfer: {last_error}") from last_error


def issue_from_url(url: str) -> Dict[str, Any]:
    match = re.fullmatch(
        r"https://github\.com/([^/]+)/([^/]+)/issues/(\d+)",
        url.rstrip("/"),
        re.IGNORECASE,
    )
    if not match:
        raise RuntimeError(f"Unsupported GitHub issue URL: {url}")
    payload = gh_json(
        ["gh", "api", f"repos/{match.group(1)}/{match.group(2)}/issues/{match.group(3)}"]
    )
    repository_match = re.search(r"/repos/([^/]+/[^/]+)$", payload["repository_url"])
    if not repository_match:
        raise RuntimeError(f"GitHub returned an invalid repository URL for {url}")
    return {
        "id": payload["node_id"],
        "number": payload["number"],
        "url": payload["html_url"],
        "state": payload["state"].upper(),
        "repository": {"nameWithOwner": repository_match.group(1)},
        "labels": {
            "nodes": [{"name": label["name"]} for label in payload.get("labels") or []]
        },
        "assignees": {
            "nodes": [{"login": assignee["login"]} for assignee in payload.get("assignees") or []]
        },
        "milestone": (
            {
                "title": payload["milestone"]["title"],
                "dueOn": payload["milestone"].get("due_on"),
            }
            if payload.get("milestone")
            else None
        ),
    }


def issue_from_transfer_output(output: str, target: str) -> Optional[Dict[str, Any]]:
    owner, repository = parse_repo(target)
    pattern = re.compile(
        rf"https://github\.com/{re.escape(owner)}/{re.escape(repository)}/issues/(\d+)",
        re.IGNORECASE,
    )
    match = pattern.search(output)
    if not match:
        return None
    return issue_from_url(match.group(0))


def resolve_issue_location(issue: Dict[str, Any]) -> Dict[str, Any]:
    transfer_url = (issue.get("transfer") or {}).get("url")
    if transfer_url:
        try:
            identity = issue_from_url(transfer_url)
            issue.setdefault("transfer", {})["new_id"] = identity["id"]
            return identity
        except RuntimeError:
            pass
    try:
        identity = issue_from_url(issue["original_url"])
        if identity["id"] != issue["id"]:
            issue.setdefault("transfer", {})["new_id"] = identity["id"]
        return identity
    except RuntimeError as rest_error:
        try:
            return wait_for_issue_location(current_issue_id(issue))
        except RuntimeError:
            raise rest_error


def ensure_project_item(issue: Dict[str, Any], state: Dict[str, Any]) -> str:
    location = resolve_issue_location(issue)
    issue_id = location["id"]
    last_error = None
    for attempt in range(15):
        try:
            item = current_project_items(state["project"]["id"]).get(issue_id)
        except RuntimeError as exc:
            last_error = exc
            item = None
        if item:
            return item["id"]
        if attempt < 14:
            time.sleep(2)
    if last_error:
        raise RuntimeError(
            f"Project items did not become consistent after transfer: {last_error}"
        ) from last_error
    mutation = """
mutation($projectId:ID!, $contentId:ID!) {
  addProjectV2ItemById(input:{projectId:$projectId, contentId:$contentId}) { item { id } }
}
"""
    data = graphql(mutation, {"projectId": state["project"]["id"], "contentId": issue_id})
    return data["addProjectV2ItemById"]["item"]["id"]


def restore_field_values(item_id: str, issue: Dict[str, Any], state: Dict[str, Any]) -> None:
    mutation = """
mutation($projectId:ID!, $itemId:ID!, $fieldId:ID!, $value:ProjectV2FieldValue!) {
  updateProjectV2ItemFieldValue(
    input:{projectId:$projectId, itemId:$itemId, fieldId:$fieldId, value:$value}
  ) { projectV2Item { id } }
}
"""
    keys = {
        "ProjectV2ItemFieldSingleSelectValue": ("singleSelectOptionId", "optionId"),
        "ProjectV2ItemFieldTextValue": ("text", "text"),
        "ProjectV2ItemFieldNumberValue": ("number", "number"),
        "ProjectV2ItemFieldDateValue": ("date", "date"),
        "ProjectV2ItemFieldIterationValue": ("iterationId", "iterationId"),
    }
    actual_values: Dict[str, Dict[str, Any]] = {}
    last_error = None
    for attempt in range(15):
        try:
            actual_values = project_item_field_values(item_id)
        except RuntimeError as exc:
            last_error = exc
            actual_values = {}
        if all(
            (
                actual_values.get(expected["field_id"])
                and comparable_field_value(actual_values[expected["field_id"]])
                == comparable_field_value(expected)
            )
            for expected in issue["field_values"]
        ):
            return
        if attempt < 14:
            time.sleep(2)
    if last_error and not actual_values:
        raise RuntimeError(
            f"Project field values did not become consistent after transfer: {last_error}"
        ) from last_error
    for field_value in issue["field_values"]:
        if field_value["data_type"] not in WRITABLE_PROJECT_DATA_TYPES:
            raise RuntimeError(
                f"Project field {field_value['field_name']!r} is not writable by this workflow"
            )
        target_key, source_key = keys[field_value["type"]]
        value = field_value.get(source_key)
        if value is None:
            continue
        actual = actual_values.get(field_value["field_id"])
        if actual and comparable_field_value(actual) == value:
            continue
        graphql(
            mutation,
            {
                "projectId": state["project"]["id"],
                "itemId": item_id,
                "fieldId": field_value["field_id"],
                "value": {target_key: value},
            },
        )


def project_item_field_values(item_id: str) -> Dict[str, Dict[str, Any]]:
    query = """
query($itemId:ID!) {
  node(id:$itemId) {
    ... on ProjectV2Item {
      fieldValues(first:100) {
        nodes {
          ... on ProjectV2ItemFieldSingleSelectValue {
            __typename name optionId
            field { ... on ProjectV2FieldCommon { id name dataType } }
          }
          ... on ProjectV2ItemFieldTextValue {
            __typename text
            field { ... on ProjectV2FieldCommon { id name dataType } }
          }
          ... on ProjectV2ItemFieldNumberValue {
            __typename number
            field { ... on ProjectV2FieldCommon { id name dataType } }
          }
          ... on ProjectV2ItemFieldDateValue {
            __typename date
            field { ... on ProjectV2FieldCommon { id name dataType } }
          }
          ... on ProjectV2ItemFieldIterationValue {
            __typename title iterationId
            field { ... on ProjectV2FieldCommon { id name dataType } }
          }
        }
      }
    }
  }
}
"""
    node = graphql(query, {"itemId": item_id}).get("node") or {}
    return {
        value["field_id"]: value
        for value in normalize_field_values((node.get("fieldValues") or {}).get("nodes", []))
    }


def restore_parent(parent_id: str, child_id: str) -> None:
    mutation = """
mutation($parentId:ID!, $childId:ID!) {
  addSubIssue(input:{issueId:$parentId, subIssueId:$childId, replaceParent:true}) {
    issue { id }
    subIssue { id }
  }
}
"""
    graphql(mutation, {"parentId": parent_id, "childId": child_id})


def repair_issue_metadata(issue: Dict[str, Any], location: Dict[str, Any], state: Dict[str, Any]) -> None:
    number = location["number"]
    expected_labels = {label["name"] for label in issue["labels"]}
    actual_labels = {label["name"] for label in (location.get("labels") or {}).get("nodes", [])}
    missing_labels = sorted(expected_labels - actual_labels)
    if missing_labels:
        code, output, error = run(
            [
                "gh", "issue", "edit", str(number), "--repo", state["target"],
                "--add-label", ",".join(missing_labels),
            ]
        )
        if code != 0:
            raise RuntimeError(error or output or f"Failed to restore labels on issue #{number}")
    expected_milestone = issue.get("milestone")
    actual_milestone = location.get("milestone")
    if expected_milestone and (
        not actual_milestone
        or milestone_key(expected_milestone)
        != milestone_key({"title": actual_milestone["title"], "due_on": actual_milestone.get("dueOn")})
    ):
        code, output, error = run(
            [
                "gh", "issue", "edit", str(number), "--repo", state["target"],
                "--milestone", expected_milestone["title"],
            ]
        )
        if code != 0:
            raise RuntimeError(error or output or f"Failed to restore milestone on issue #{number}")


def move_issue(issue: Dict[str, Any], state: Dict[str, Any]) -> None:
    issue_id = current_issue_id(issue)
    location = resolve_issue_location(issue)
    repository = location["repository"]["nameWithOwner"]
    if repository.casefold() == state["source"].casefold():
        code, output, error = run(
            [
                "gh", "issue", "transfer", str(issue["original_number"]),
                state["target"], "--repo", state["source"],
            ]
        )
        if code != 0:
            raise RuntimeError(error or output or "gh issue transfer failed")
        identity = issue_from_transfer_output(output, state["target"])
        if not identity:
            identity = issue_from_url(issue["original_url"])
        location = identity
        if location.get("id") and location["id"] != issue["id"]:
            issue.setdefault("transfer", {})["new_id"] = location["id"]
        repository = location["repository"]["nameWithOwner"]
    if repository.casefold() != state["target"].casefold():
        raise RuntimeError(f"Issue is in unexpected repository {repository}")
    issue["transfer"] = {
        "status": "moved",
        "at": now(),
        "new_id": location["id"],
        "number": location["number"],
        "url": location["url"],
    }


def reconcile_issue_metadata(issue: Dict[str, Any], state: Dict[str, Any]) -> None:
    location = resolve_issue_location(issue)
    repository = location["repository"]["nameWithOwner"]
    if repository.casefold() != state["target"].casefold():
        raise RuntimeError(f"Issue is in unexpected repository {repository}")
    repair_issue_metadata(issue, location, state)
    item_id = ensure_project_item(issue, state)
    restore_field_values(item_id, issue, state)
    issue["project_item_id"] = item_id
    issue["transfer"] = {
        "status": "transferred",
        "at": now(),
        "new_id": location["id"],
        "number": location["number"],
        "url": location["url"],
    }


def find_pilot_group(state: Dict[str, Any], feature: Optional[int]) -> List[Dict[str, Any]]:
    groups = transfer_groups(state["issues"])
    if feature is None:
        return groups[0]
    for group in groups:
        if group[0]["original_number"] == feature:
            return group
    raise RuntimeError(f"Feature/root issue #{feature} is not a selected transfer group")


def pending_issues(issues: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [issue for issue in issues if issue.get("transfer", {}).get("status") != "transferred"]


def execute_transfer_stage(
    args: argparse.Namespace,
    state: Dict[str, Any],
    stage: str,
    selected: List[Dict[str, Any]],
) -> int:
    remaining = pending_issues(selected)
    expected = confirmation(stage.upper(), state, len(remaining))
    print(f"[{stage.upper()}] Issues pending: {len(remaining)}")
    for issue in remaining:
        print(f"  #{issue['original_number']} {issue['title']}")
    if not args.execute:
        print(f"No changes made. To run this stage, add --execute --confirm {expected!r}")
        return 0
    if args.confirm != expected:
        print(f"ERROR: --execute requires --confirm {expected!r}", file=sys.stderr)
        return 2
    if not state["metadata"].get("prepared"):
        raise RuntimeError("Target metadata is not prepared; run the prepare stage first")
    diff = metadata_diff(state)
    if diff["missing_labels"] or diff["missing_milestones"] or diff["milestone_conflicts"]:
        raise RuntimeError("Target metadata changed after preparation; rerun the prepare stage")
    transferred_ids = {
        issue["id"] for issue in state["issues"]
        if issue.get("transfer", {}).get("status") == "transferred"
    }
    for issue in remaining:
        try:
            move_issue(issue, state)
            state["updated_at"] = now()
            state["events"].append(
                {
                    "at": now(),
                    "action": f"{stage}-move",
                    "issue_id": issue["id"],
                    "original_number": issue["original_number"],
                }
            )
            atomic_write(args.state, state)
            print(f"  moved #{issue['original_number']} -> {issue['transfer']['url']}")
            transferred_ids.add(issue["id"])
        except RuntimeError as exc:
            issue.setdefault("transfer", {}).update({"status": "failed", "at": now(), "error": str(exc)})
            state["updated_at"] = now()
            atomic_write(args.state, state)
            raise
    for issue in selected:
        if issue.get("transfer", {}).get("status") == "transferred":
            continue
        try:
            reconcile_issue_metadata(issue, state)
            state["updated_at"] = now()
            state["events"].append(
                {
                    "at": now(),
                    "action": f"{stage}-reconcile",
                    "issue_id": issue["id"],
                    "original_number": issue["original_number"],
                }
            )
            atomic_write(args.state, state)
            print(f"  reconciled #{issue['original_number']} -> {issue['transfer']['url']}")
            transferred_ids.add(issue["id"])
        except RuntimeError as exc:
            issue.setdefault("transfer", {}).update({"status": "failed", "at": now(), "error": str(exc)})
            state["updated_at"] = now()
            atomic_write(args.state, state)
            raise
    for child in selected:
        parent_id = child.get("parent_id")
        if parent_id:
            parent = next((issue for issue in state["issues"] if issue["id"] == parent_id), None)
            expected_parent_id = current_issue_id(parent) if parent else parent_id
            child_location = wait_for_issue_location(current_issue_id(child))
            if (child_location.get("parent") or {}).get("id") != expected_parent_id:
                restore_parent(expected_parent_id, current_issue_id(child))
    state["events"].append({"at": now(), "action": f"{stage}-complete", "count": len(selected)})
    state["updated_at"] = now()
    atomic_write(args.state, state)
    print(f"{stage.capitalize()} stage completed.")
    return 0


def command_pilot(args: argparse.Namespace) -> int:
    state = load_state(args.state)
    return execute_transfer_stage(args, state, "pilot", find_pilot_group(state, args.feature))


def command_transfer(args: argparse.Namespace) -> int:
    state = load_state(args.state)
    ordered = [issue for group in transfer_groups(state["issues"]) for issue in group]
    return execute_transfer_stage(args, state, "transfer", ordered)


def current_project_items(project_id: str) -> Dict[str, Dict[str, Any]]:
    return {
        (item.get("content") or {}).get("id"): item
        for item in list_project_items(project_id)
        if (item.get("content") or {}).get("id")
    }


def field_value_map(item: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        value["field_id"]: value
        for value in normalize_field_values((item.get("fieldValues") or {}).get("nodes", []))
    }


def comparable_field_value(value: Dict[str, Any]) -> Any:
    keys = {
        "ProjectV2ItemFieldSingleSelectValue": "optionId",
        "ProjectV2ItemFieldTextValue": "text",
        "ProjectV2ItemFieldNumberValue": "number",
        "ProjectV2ItemFieldDateValue": "date",
        "ProjectV2ItemFieldIterationValue": "iterationId",
    }
    return value.get(keys[value["type"]])


def command_verify(args: argparse.Namespace) -> int:
    state = load_state(args.state)
    project_items = current_project_items(state["project"]["id"])
    failures = []
    checked = 0
    transferred_ids = {
        issue["id"] for issue in state["issues"]
        if issue.get("transfer", {}).get("status") == "transferred"
    }
    for issue in state["issues"]:
        transferred = issue["id"] in transferred_ids
        if not transferred and not args.require_complete:
            continue
        checked += 1
        issue_id = current_issue_id(issue)
        location = issue_location(issue_id)
        repository = location["repository"]["nameWithOwner"]
        if repository.casefold() != state["target"].casefold():
            failures.append(f"#{issue['original_number']}: repository is {repository}")
            continue
        item = project_items.get(issue_id)
        if not item:
            failures.append(f"#{issue['original_number']}: missing from Project")
            continue
        actual_fields = field_value_map(item)
        for expected in issue["field_values"]:
            actual = actual_fields.get(expected["field_id"])
            if not actual or comparable_field_value(actual) != comparable_field_value(expected):
                failures.append(
                    f"#{issue['original_number']}: Project field {expected['field_name']!r} does not match"
                )
        parent_id = issue.get("parent_id")
        if parent_id:
            parent = next((value for value in state["issues"] if value["id"] == parent_id), None)
            expected_parent_id = current_issue_id(parent) if parent else parent_id
            if (location.get("parent") or {}).get("id") != expected_parent_id:
                failures.append(f"#{issue['original_number']}: parent relationship does not match")
        expected_labels = {label["name"] for label in issue["labels"]}
        actual_labels = {label["name"] for label in (location.get("labels") or {}).get("nodes", [])}
        if expected_labels != actual_labels:
            failures.append(f"#{issue['original_number']}: labels do not match")
        expected_assignees = set(issue["assignees"])
        actual_assignees = {
            assignee["login"] for assignee in (location.get("assignees") or {}).get("nodes", [])
        }
        if expected_assignees != actual_assignees:
            failures.append(f"#{issue['original_number']}: assignees do not match")
        expected_milestone = issue.get("milestone")
        actual_milestone = location.get("milestone")
        if expected_milestone and (
            not actual_milestone
            or milestone_key(expected_milestone) != milestone_key(
                {"title": actual_milestone["title"], "due_on": actual_milestone.get("dueOn")}
            )
        ):
            failures.append(f"#{issue['original_number']}: milestone does not match")
    if args.require_complete and len(transferred_ids) != len(state["issues"]):
        failures.append(f"{len(state['issues']) - len(transferred_ids)} selected issues are not marked transferred")
    print(f"[VERIFY] Checked issues: {checked}")
    print(f"[VERIFY] Failures: {len(failures)}")
    for failure in failures:
        print(f"ERROR: {failure}", file=sys.stderr)
    state["events"].append(
        {"at": now(), "action": "verify", "checked": checked, "failures": len(failures), "complete": args.require_complete}
    )
    state["updated_at"] = now()
    atomic_write(args.state, state)
    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    plan = subparsers.add_parser("plan", help="Create a read-only transfer inventory and checkpoint")
    plan.add_argument("--source", required=True, help="Source repository in OWNER/REPO form")
    plan.add_argument("--target", required=True, help="Target repository in OWNER/REPO form")
    plan.add_argument("--project-owner", required=True, help="User or organization owning the Project")
    plan.add_argument("--project", required=True, type=int, help="Existing Project number")
    plan.add_argument("--state", required=True, type=Path, help="Checkpoint JSON output path")
    plan.add_argument(
        "--include-all-project-issues",
        action="store_true",
        help="Select every source-repository issue in the Project instead of deployment-managed issues only",
    )
    plan.add_argument(
        "--skip-closed",
        action="store_true",
        help="Exclude closed issues from transfer and record them in the checkpoint",
    )
    plan.set_defaults(handler=command_plan)

    backup = subparsers.add_parser("backup", help="Export selected issues and Project metadata before transfer")
    backup.add_argument("--state", required=True, type=Path)
    backup.add_argument("--output", type=Path, help="New backup directory; defaults beside the checkpoint")
    backup.set_defaults(handler=command_backup)

    backup_verify = subparsers.add_parser(
        "backup-verify",
        help="Verify backup identities, counts, JSON structure, and SHA-256 checksums",
    )
    backup_verify.add_argument("--state", required=True, type=Path)
    backup_verify.add_argument("--backup", type=Path, help="Backup directory; defaults to the recorded path")
    backup_verify.set_defaults(handler=command_backup_verify)

    for name, handler in (("prepare", command_prepare), ("pilot", command_pilot), ("transfer", command_transfer)):
        command = subparsers.add_parser(name)
        command.add_argument("--state", required=True, type=Path)
        command.add_argument("--execute", action="store_true")
        command.add_argument("--confirm")
        if name == "pilot":
            command.add_argument("--feature", type=int, help="Original Feature/root issue number")
        command.set_defaults(handler=handler)

    verify = subparsers.add_parser("verify", help="Verify transferred issue metadata and Project state")
    verify.add_argument("--state", required=True, type=Path)
    verify.add_argument("--require-complete", action="store_true")
    verify.set_defaults(handler=command_verify)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command != "backup-verify":
            code, _, _ = run(["gh", "auth", "status"])
            if code != 0:
                raise RuntimeError("GitHub CLI authentication failed; run 'gh auth status'")
        return args.handler(args)
    except (RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
