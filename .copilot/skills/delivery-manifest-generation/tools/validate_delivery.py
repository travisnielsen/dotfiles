#!/usr/bin/env python3
"""Validate a generated delivery manifest and its hierarchy invariants."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

try:
    import yaml
    from jsonschema import Draft202012Validator
except ImportError as exc:
    print(f"ERROR: Missing validation dependency: {exc.name}", file=sys.stderr)
    print("Install PyYAML and jsonschema before validating.", file=sys.stderr)
    raise SystemExit(2) from exc


DEFAULT_SCHEMA = Path(__file__).resolve().parents[1] / "references" / "delivery.schema.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate delivery.yaml against its JSON Schema and hierarchy rules."
    )
    parser.add_argument("manifest", type=Path, help="Path to the generated delivery.yaml")
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA,
        help="JSON Schema path (default: the schema bundled with this skill)",
    )
    return parser.parse_args()


def load_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"manifest not found: {path}") from None
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("manifest root must be an object")
    return data


def load_schema(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"schema not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON Schema in {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("schema root must be an object")
    return data


def format_path(parts: list[Any]) -> str:
    return ".".join(str(part) for part in parts) or "<root>"


def schema_errors(manifest: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(manifest), key=lambda error: list(error.absolute_path))
    return [f"{format_path(list(error.absolute_path))}: {error.message}" for error in errors]


def hierarchy_errors(manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    identifiers: list[str] = []

    for epic in manifest.get("epics", []):
        epic_id = epic.get("id")
        if not isinstance(epic_id, str):
            continue
        identifiers.append(epic_id)

        for feature in epic.get("features", []):
            feature_id = feature.get("id")
            if not isinstance(feature_id, str):
                continue
            identifiers.append(feature_id)
            if not feature_id.startswith(f"{epic_id}-F"):
                errors.append(f"{feature_id}: feature ID must be prefixed by parent {epic_id}")

            for story in feature.get("stories", []):
                story_id = story.get("id")
                if not isinstance(story_id, str):
                    continue
                identifiers.append(story_id)
                if not story_id.startswith(f"{feature_id}-S"):
                    errors.append(f"{story_id}: story ID must be prefixed by parent {feature_id}")

    duplicates = sorted(identifier for identifier, count in Counter(identifiers).items() if count > 1)
    errors.extend(f"{identifier}: duplicate work-item ID" for identifier in duplicates)
    return errors


def main() -> int:
    args = parse_args()
    try:
        manifest = load_yaml(args.manifest)
        schema = load_schema(args.schema)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    errors = schema_errors(manifest, schema) + hierarchy_errors(manifest)
    if errors:
        print(f"INVALID: {args.manifest}", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    epics = manifest.get("epics", [])
    features = [feature for epic in epics for feature in epic.get("features", [])]
    stories = [story for feature in features for story in feature.get("stories", [])]
    print(
        f"VALID: {args.manifest} "
        f"({len(epics)} epics, {len(features)} features, {len(stories)} stories)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
