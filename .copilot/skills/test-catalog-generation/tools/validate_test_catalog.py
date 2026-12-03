#!/usr/bin/env python3
"""Validate a test catalog, internal references, and optional backlog traceability."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

try:
    import yaml
    from jsonschema import Draft202012Validator, FormatChecker
except ImportError as exc:
    print(f"ERROR: Missing validation dependency: {exc.name}", file=sys.stderr)
    print("Install PyYAML and jsonschema before validating.", file=sys.stderr)
    raise SystemExit(2) from exc


DEFAULT_SCHEMA = Path(__file__).resolve().parents[1] / "references" / "test-catalog.schema.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate test-catalog.yaml and optional delivery.yaml references."
    )
    parser.add_argument("catalog", type=Path, help="Path to test-catalog.yaml")
    parser.add_argument(
        "--schema", type=Path, default=DEFAULT_SCHEMA, help="Test catalog JSON Schema path"
    )
    parser.add_argument(
        "--delivery", type=Path, help="Optional delivery.yaml for bidirectional traceability"
    )
    return parser.parse_args()


def load_yaml(path: Path, label: str) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"{label} not found: {path}") from None
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{label} root must be an object")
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


def schema_errors(catalog: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(catalog), key=lambda error: list(error.absolute_path))
    return [f"{format_path(list(error.absolute_path))}: {error.message}" for error in errors]


def duplicate_errors(kind: str, values: list[str]) -> list[str]:
    duplicates = sorted(value for value, count in Counter(values).items() if count > 1)
    return [f"{kind} {value}: duplicate ID" for value in duplicates]


def internal_errors(catalog: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    cases = catalog.get("test_cases", [])
    suites = catalog.get("test_suites", [])
    plans = catalog.get("test_plans", [])
    configurations = catalog.get("configurations", [])
    runs = catalog.get("imported_runs", [])

    case_ids = [item.get("id") for item in cases if isinstance(item.get("id"), str)]
    suite_ids = [item.get("id") for item in suites if isinstance(item.get("id"), str)]
    plan_ids = [item.get("id") for item in plans if isinstance(item.get("id"), str)]
    config_ids = [item.get("id") for item in configurations if isinstance(item.get("id"), str)]
    run_ids = [item.get("id") for item in runs if isinstance(item.get("id"), str)]

    for kind, values in (
        ("test case", case_ids),
        ("test suite", suite_ids),
        ("test plan", plan_ids),
        ("configuration", config_ids),
        ("test run", run_ids),
    ):
        errors.extend(duplicate_errors(kind, values))

    case_set, suite_set = set(case_ids), set(suite_ids)
    plan_set, config_set = set(plan_ids), set(config_ids)

    for case in cases:
        case_id = case.get("id", "<unknown>")
        sequences = [step.get("sequence") for step in case.get("steps", [])]
        if all(isinstance(value, int) for value in sequences):
            expected = list(range(1, len(sequences) + 1))
            if sequences != expected:
                errors.append(f"test case {case_id}: step sequences must be contiguous from 1")
        for config_id in case.get("configuration_ids", []):
            if config_id not in config_set:
                errors.append(f"test case {case_id}: unknown configuration {config_id}")

    for suite in suites:
        suite_id = suite.get("id", "<unknown>")
        for case_id in suite.get("test_case_ids", []):
            if case_id not in case_set:
                errors.append(f"test suite {suite_id}: unknown test case {case_id}")
        for config_id in suite.get("configuration_ids", []):
            if config_id not in config_set:
                errors.append(f"test suite {suite_id}: unknown configuration {config_id}")

    for plan in plans:
        plan_id = plan.get("id", "<unknown>")
        for suite_id in plan.get("suite_ids", []):
            if suite_id not in suite_set:
                errors.append(f"test plan {plan_id}: unknown test suite {suite_id}")
        for config_id in plan.get("configuration_ids", []):
            if config_id not in config_set:
                errors.append(f"test plan {plan_id}: unknown configuration {config_id}")

    for run in runs:
        run_id = run.get("id", "<unknown>")
        plan_id = run.get("test_plan_id")
        if plan_id is not None and plan_id not in plan_set:
            errors.append(f"test run {run_id}: unknown test plan {plan_id}")
        for result in run.get("results", []):
            case_id = result.get("test_case_id")
            if case_id not in case_set:
                errors.append(f"test run {run_id}: unknown test case {case_id}")
            config_id = result.get("configuration_id")
            if config_id is not None and config_id not in config_set:
                errors.append(f"test run {run_id}: unknown configuration {config_id}")

    return errors


def delivery_errors(catalog: dict[str, Any], delivery: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    catalog_ids = {
        case.get("id") for case in catalog.get("test_cases", []) if isinstance(case.get("id"), str)
    }
    features: dict[str, dict[str, Any]] = {}
    stories: dict[str, dict[str, Any]] = {}
    for epic in delivery.get("epics", []):
        for feature in epic.get("features", []):
            if isinstance(feature.get("id"), str):
                features[feature["id"]] = feature
            for story in feature.get("stories", []):
                if isinstance(story.get("id"), str):
                    stories[story["id"]] = story

    expected_backlinks: dict[tuple[str, str], set[str]] = {}
    for case in catalog.get("test_cases", []):
        case_id = case.get("id")
        if not isinstance(case_id, str):
            continue
        traceability = case.get("traceability", {})
        for kind, index in (("feature_ids", features), ("story_ids", stories)):
            for target_id in traceability.get(kind, []):
                if target_id not in index:
                    errors.append(f"test case {case_id}: unknown delivery target {target_id}")
                else:
                    expected_backlinks.setdefault((kind, target_id), set()).add(case_id)

    for kind, target_label, index in (
        ("feature_ids", "feature", features),
        ("story_ids", "story", stories),
    ):
        for target_id, item in index.items():
            for case_id in item.get("test_ids", []):
                if case_id not in catalog_ids:
                    errors.append(f"delivery item {target_id}: unknown test case {case_id}")
            expected = expected_backlinks.get((kind, target_id), set())
            actual = set(item.get("test_ids", []))
            for case_id in sorted(expected - actual):
                errors.append(f"delivery item {target_id}: missing backlink to test case {case_id}")
            for case_id in sorted(actual - expected):
                errors.append(f"test case {case_id}: missing {target_label} link to {target_id}")

    return errors


def main() -> int:
    args = parse_args()
    try:
        catalog = load_yaml(args.catalog, "catalog")
        schema = load_schema(args.schema)
        delivery = load_yaml(args.delivery, "delivery") if args.delivery else None
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    errors = schema_errors(catalog, schema) + internal_errors(catalog)
    if delivery is not None:
        errors.extend(delivery_errors(catalog, delivery))
    if errors:
        print(f"INVALID: {args.catalog}", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    print(
        f"VALID: {args.catalog} "
        f"({len(catalog.get('test_cases', []))} cases, "
        f"{len(catalog.get('test_suites', []))} suites, "
        f"{len(catalog.get('test_plans', []))} plans, "
        f"{len(catalog.get('imported_runs', []))} runs)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
