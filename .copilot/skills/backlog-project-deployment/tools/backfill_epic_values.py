#!/usr/bin/env python3
"""Backfill Epic single-select values from an explicitly selected delivery manifest.

This script requires Epic field to already exist (use ensure_epic_field.py first).
It maps Source ID in issue body to epic option names and updates project items.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

SOURCE_RE = re.compile(r"source\s*id\*{0,2}\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)


def run(cmd, timeout=120):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except subprocess.TimeoutExpired as exc:
        return 124, "", str(exc)


def graphql(query, vars_=None):
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    if vars_:
        for k, v in vars_.items():
            if isinstance(v, int):
                cmd += ["-F", f"{k}={v}"]
            else:
                cmd += ["-f", f"{k}={v}"]
    return run(cmd)


def load_epic_map(source_yaml: Path):
    with source_yaml.open() as f:
        data = yaml.safe_load(f)
    m = {}
    for epic in data.get("epics", []):
        option = epic["title"]
        for feature in epic.get("features", []):
            feature_ids = {
                str(feature.get("source_id") or feature["id"]),
                str(feature["id"]),
                f"{epic['id']}-{feature['id']}",
            }
            for source_id in feature_ids:
                m[source_id] = option
            for story in feature.get("stories", []):
                story_ids = {
                    str(story.get("source_id") or story["id"]),
                    str(story["id"]),
                    f"{epic['id']}-{feature['id']}-{story['id']}",
                }
                for source_id in story_ids:
                    m[source_id] = option
    return m


def get_project_context(owner, repo, project_number):
    q = """
query($owner:String!, $n:Int!) {
    repositoryOwner(login:$owner) {
        ... on User { projectV2(number:$n) {
      id
      fields(first:100) {
        nodes {
          ... on ProjectV2SingleSelectField {
                        id name options { id name }
                    }
                }
            }
        } }
        ... on Organization { projectV2(number:$n) {
            id
            fields(first:100) {
                nodes {
                    ... on ProjectV2SingleSelectField {
                        id name options { id name }
                    }
                }
            }
        } }
    }
}
"""
    rc, out, err = graphql(q, {"owner": owner, "n": project_number})
    if rc != 0:
        raise RuntimeError(err or out)
    repository_owner = json.loads(out)["data"]["repositoryOwner"] or {}
    d = repository_owner.get("projectV2")
    if not d:
        raise RuntimeError(f"Project #{project_number} was not found for owner {owner}")
    epic_field = next((f for f in d["fields"]["nodes"] if f and f.get("name") == "Epic"), None)
    if not epic_field:
        raise RuntimeError("Epic field not found. Run ensure_epic_field.py first")
    options = {o["name"]: o["id"] for o in epic_field.get("options", [])}
    return d["id"], epic_field["id"], options


def list_project_items_with_content(project_id):
    q = """
query($id:ID!, $after:String) {
  node(id:$id) {
    ... on ProjectV2 {
      items(first:100, after:$after) {
        nodes {
          id
          content {
            ... on Issue {
              id
              number
              body
              repository { nameWithOwner }
            }
          }
          fieldValueByName(name:"Epic") {
            ... on ProjectV2ItemFieldSingleSelectValue {
              name
            }
          }
        }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""
    out = []
    after = None
    while True:
        vars_ = {"id": project_id}
        if after:
            vars_["after"] = after
        rc, payload, err = graphql(q, vars_)
        if rc != 0:
            raise RuntimeError(err or payload)
        data = json.loads(payload)["data"]["node"]["items"]
        out.extend(data["nodes"])
        if not data["pageInfo"]["hasNextPage"]:
            break
        after = data["pageInfo"]["endCursor"]
    return out


def set_epic(project_id, item_id, field_id, option_id):
    m = """
mutation($projectId:ID!, $itemId:ID!, $fieldId:ID!, $optionId:String!) {
  updateProjectV2ItemFieldValue(input:{
    projectId:$projectId,
    itemId:$itemId,
    fieldId:$fieldId,
    value:{singleSelectOptionId:$optionId}
  }) {
    projectV2Item { id }
  }
}
"""
    rc, out, err = graphql(m, {
        "projectId": project_id,
        "itemId": item_id,
        "fieldId": field_id,
        "optionId": option_id,
    })
    return rc == 0


def main():
    p = argparse.ArgumentParser(description="Backfill Epic values for project items")
    p.add_argument("--owner", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--project", required=True, type=int)
    p.add_argument("--source-yaml", required=True, type=Path)
    p.add_argument("--dry-run", action="store_true", help="Preview Epic value updates without writing")
    args = p.parse_args()

    epic_map = load_epic_map(Path(args.source_yaml))
    project_id, epic_field_id, options = get_project_context(args.owner, args.repo, args.project)
    items = list_project_items_with_content(project_id)

    target_repo = f"{args.owner}/{args.repo}"
    updates = 0
    checked = 0
    missing_source = 0
    missing_option = 0

    for item in items:
        content = item.get("content") or {}
        if content.get("repository", {}).get("nameWithOwner") != target_repo:
            continue
        body = content.get("body") or ""
        match = SOURCE_RE.search(body)
        if not match:
            missing_source += 1
            continue
        source_id = match.group(1).strip()
        option_name = epic_map.get(source_id)
        if not option_name:
            missing_source += 1
            continue
        option_id = options.get(option_name)
        if not option_id:
            missing_option += 1
            continue

        checked += 1
        current = (item.get("fieldValueByName") or {}).get("name")
        if current == option_name:
            continue

        if args.dry_run:
            print(f"[DRY RUN] Would set Epic to {option_name!r} on item {item['id']}")
            updates += 1
            continue

        if set_epic(project_id, item["id"], epic_field_id, option_id):
            updates += 1

    if args.dry_run:
        print(
            f"[DRY RUN] Checked: {checked}; proposed updates: {updates}; "
            f"unmapped sources: {missing_source}; missing options: {missing_option}"
        )
        return 1 if missing_option else 0

    # Validation pass
    items2 = list_project_items_with_content(project_id)
    invalid = 0
    validated = 0
    for item in items2:
        content = item.get("content") or {}
        if content.get("repository", {}).get("nameWithOwner") != target_repo:
            continue
        body = content.get("body") or ""
        match = SOURCE_RE.search(body)
        if not match:
            continue
        sid = match.group(1).strip()
        expected = epic_map.get(sid)
        if not expected:
            continue
        validated += 1
        got = (item.get("fieldValueByName") or {}).get("name")
        if got != expected:
            invalid += 1

    print(f"checked_items={checked}")
    print(f"updated_items={updates}")
    print(f"missing_source_or_map={missing_source}")
    print(f"missing_option={missing_option}")
    print(f"validated_items={validated}")
    print(f"invalid_after_update={invalid}")

    return 0 if invalid == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
