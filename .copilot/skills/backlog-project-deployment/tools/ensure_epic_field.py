#!/usr/bin/env python3
"""Ensure Project V2 contains Epic single-select field and required options.

This script is intended to be called directly or by deployment tooling.
It will:
1. Resolve target project ID
2. Read required epic options from the explicitly selected delivery manifest
3. Create Epic single-select field if missing
4. Validate field exists and all required options are present

Exit codes:
- 0: success
- 1: validation or API failure
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

OPTION_COLORS = ("BLUE", "GREEN", "YELLOW", "ORANGE", "RED", "PINK", "PURPLE", "GRAY")


def run_gh(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def graphql(query, variables=None):
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    if variables:
        for k, v in variables.items():
            if isinstance(v, int):
                cmd += ["-F", f"{k}={v}"]
            else:
                cmd += ["-f", f"{k}={v}"]
    return run_gh(cmd)


def load_required_options(source_yaml: Path):
    with source_yaml.open() as f:
        delivery = yaml.safe_load(f)
    options = []
    for index, epic in enumerate(delivery.get("epics", [])):
        options.append({
            "name": str(epic["title"]),
            "description": str(epic["id"]),
            "color": OPTION_COLORS[index % len(OPTION_COLORS)],
        })
    return options


def get_project_info(owner: str, repo: str, project_number: int):
    query = """
query($owner:String!, $number:Int!) {
    repositoryOwner(login:$owner) {
        __typename
        ... on User { projectV2(number:$number) {
      id
      title
      fields(first:100) {
        nodes {
          ... on ProjectV2SingleSelectField {
            id
            name
            options {
              id
              name
                            description
                            color
            }
          }
        }
      }
        } }
        ... on Organization { projectV2(number:$number) {
            id
            title
            fields(first:100) {
                nodes {
                    ... on ProjectV2SingleSelectField {
                        id
                        name
                        options { id name description color }
                    }
                }
            }
        } }
    }
}
"""
    rc, out, err = graphql(query, {"owner": owner, "number": project_number})
    if rc != 0:
        raise RuntimeError(f"Failed project query: {err or out}")

    try:
        repository_owner = json.loads(out)["data"]["repositoryOwner"] or {}
        project = repository_owner.get("projectV2")
    except (KeyError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unexpected project query response: {exc}") from exc

    if not project:
        raise RuntimeError(f"Project #{project_number} was not found for owner {owner}")
    owner_kind = str(repository_owner.get("__typename") or "owner").lower()

    epic_field = None
    for field in project.get("fields", {}).get("nodes", []):
        if field and field.get("name") == "Epic":
            epic_field = field
            break

    return {
        "project_id": project["id"],
        "project_title": project.get("title", ""),
        "project_owner_kind": owner_kind,
        "epic_field": epic_field,
    }


def option_literal(option):
    fields = []
    if option.get("id"):
        fields.append(f"id:{json.dumps(option['id'])}")
    fields.extend([
        f"name:{json.dumps(option['name'])}",
        f"description:{json.dumps(option['description'])}",
        f"color:{option['color']}",
    ])
    return "{" + ",".join(fields) + "}"


def create_epic_field(project_id: str, options):
    option_literals = ", ".join(option_literal(option) for option in options)

    mutation = f"""
mutation {{
  createProjectV2Field(input: {{
    projectId: \"{project_id}\",
    name: \"Epic\",
    dataType: SINGLE_SELECT,
    singleSelectOptions: [{option_literals}]
  }}) {{
    projectV2Field {{
      ... on ProjectV2SingleSelectField {{
        id
        name
        options {{ id name }}
      }}
    }}
  }}
}}
"""

    rc, out, err = graphql(mutation)
    if rc != 0:
        raise RuntimeError(f"Failed to create Epic field: {err or out}")

    try:
        data = json.loads(out)
        if data.get("errors"):
            raise RuntimeError(str(data["errors"]))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Failed parsing create field response: {exc}") from exc


def reconcile_epic_options(epic_field, required_options):
    existing = epic_field.get("options", [])
    unused = {option["id"]: option for option in existing}
    reconciled = []

    for required in required_options:
        epic_id = required["description"]
        legacy_name = f"{epic_id} — {required['name']}"
        match = next(
            (
                option for option in unused.values()
                if option.get("description") == epic_id
            ),
            None,
        )
        if not match:
            match = next(
                (
                    option for option in unused.values()
                    if option.get("name") in {legacy_name, required["name"]}
                ),
                None,
            )

        reconciled.append({
            **required,
            **({"id": match["id"], "color": match.get("color") or required["color"]} if match else {}),
        })
        if match:
            unused.pop(match["id"])

    for option in unused.values():
        reconciled.append({
            "id": option["id"],
            "name": option["name"],
            "description": option.get("description") or "",
            "color": option.get("color") or "GRAY",
        })

    current = [
        {
            "id": option["id"],
            "name": option["name"],
            "description": option.get("description") or "",
            "color": option.get("color") or "GRAY",
        }
        for option in existing
    ]
    return reconciled, reconciled != current


def update_epic_field(field_id: str, options):
    option_literals = ", ".join(option_literal(option) for option in options)
    mutation = f"""
mutation {{
  updateProjectV2Field(input: {{
    fieldId: {json.dumps(field_id)},
    singleSelectOptions: [{option_literals}]
  }}) {{
    projectV2Field {{
      ... on ProjectV2SingleSelectField {{
        id
        name
        options {{ id name description color }}
      }}
    }}
  }}
}}
"""
    rc, out, err = graphql(mutation)
    if rc != 0:
        raise RuntimeError(f"Failed to update Epic field options: {err or out}")

    try:
        data = json.loads(out)
        if data.get("errors"):
            raise RuntimeError(str(data["errors"]))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Failed parsing update field response: {exc}") from exc


def validate_epic_field(epic_field, required_options):
    if not epic_field:
        return False, ["Epic field is missing"]

    existing = {
        (option["name"], option.get("description") or "")
        for option in epic_field.get("options", [])
    }
    missing = [
        option for option in required_options
        if (option["name"], option["description"]) not in existing
    ]
    if missing:
        formatted = ", ".join(
            f"{option['name']} (description: {option['description']})"
            for option in missing
        )
        return False, [f"Epic field missing options: {formatted}"]

    return True, []


def main():
    parser = argparse.ArgumentParser(description="Ensure Epic single-select field exists and is validated")
    parser.add_argument("--owner", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--project", required=True, type=int)
    parser.add_argument("--source-yaml", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Preview field changes without writing")
    args = parser.parse_args()

    source_yaml = args.source_yaml
    if not source_yaml.exists():
        print(f"ERROR: Source YAML not found at {source_yaml}", file=sys.stderr)
        return 1

    required_options = load_required_options(source_yaml)
    print(f"[Epic Setup] Required options from YAML: {len(required_options)}")

    try:
        info = get_project_info(args.owner, args.repo, args.project)
        print(f"[Epic Setup] Project found: {info['project_title']} (#{args.project}, {info['project_owner_kind']}-owned)")

        if not info["epic_field"]:
            if args.dry_run:
                print("[DRY RUN] Would create Epic field with the required options.")
                print(json.dumps(required_options, indent=2))
                return 0
            print("[Epic Setup] Epic field not found. Creating single-select field...")
            create_epic_field(info["project_id"], required_options)
            info = get_project_info(args.owner, args.repo, args.project)
        else:
            reconciled, changed = reconcile_epic_options(info["epic_field"], required_options)
            if changed:
                if args.dry_run:
                    print("[DRY RUN] Would reconcile Epic option labels and descriptions:")
                    print(json.dumps(reconciled, indent=2))
                    return 0
                print("[Epic Setup] Updating Epic option labels and descriptions...")
                update_epic_field(info["epic_field"]["id"], reconciled)
                info = get_project_info(args.owner, args.repo, args.project)

        ok, errors = validate_epic_field(info["epic_field"], required_options)
        if not ok:
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1

        print("[Epic Setup] Epic single-select field exists and is validated")
        return 0

    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
