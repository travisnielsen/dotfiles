import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("transfer_project_issues.py")
SPEC = importlib.util.spec_from_file_location("transfer_project_issues", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(MODULE)


def project_item(number, body, labels, parent_id=None, repository="octo/source"):
    return {
        "id": f"ITEM-{number}",
        "fieldValues": {"nodes": []},
        "content": {
            "id": f"ISSUE-{number}",
            "number": number,
            "title": f"Issue {number}",
            "url": f"https://example.test/issues/{number}",
            "body": body,
            "state": "OPEN",
            "repository": {"nameWithOwner": repository},
            "labels": {
                "nodes": [
                    {"name": label, "color": "123456", "description": ""}
                    for label in labels
                ]
            },
            "assignees": {"nodes": []},
            "milestone": None,
            "parent": {"id": parent_id, "number": 1, "repository": {"nameWithOwner": repository}}
            if parent_id
            else None,
        },
    }


class TransferProjectIssuesTests(unittest.TestCase):
    def test_default_selection_is_limited_to_managed_issues(self):
        items = [
            project_item(1, "- **Manifest ID**: E1-F1", ["type:feature"]),
            project_item(2, "ordinary issue", ["bug"]),
            project_item(3, "- **Source ID**: S1", ["type:story"]),
            project_item(4, "- **Manifest ID**: E2-F1", ["type:feature"], repository="octo/other"),
        ]
        selected = MODULE.select_issues(items, "octo/source", include_all=False)
        self.assertEqual([issue["original_number"] for issue in selected], [1, 3])

    def test_explicit_all_selection_includes_unmanaged_project_issues(self):
        items = [
            project_item(1, "- **Manifest ID**: E1-F1", ["type:feature"]),
            project_item(2, "ordinary issue", ["bug"]),
        ]
        selected = MODULE.select_issues(items, "octo/source", include_all=True)
        self.assertEqual([issue["original_number"] for issue in selected], [1, 2])

    def test_transfer_groups_keep_parent_before_children(self):
        items = [
            project_item(10, "- **Manifest ID**: E1-F1", ["type:feature"]),
            project_item(11, "- **Manifest ID**: E1-F1-S1", ["type:story"], parent_id="ISSUE-10"),
            project_item(12, "- **Manifest ID**: E2-F1", ["type:feature"]),
        ]
        selected = MODULE.select_issues(items, "octo/source", include_all=False)
        groups = MODULE.transfer_groups(selected)
        self.assertEqual(
            [[issue["original_number"] for issue in group] for group in groups],
            [[10, 11], [12]],
        )

    def test_confirmation_is_bound_to_source_target_project_and_count(self):
        state = {
            "source": "octo/source",
            "target": "octo/target",
            "project": {"owner": "octo", "number": 3},
        }
        self.assertEqual(
            MODULE.confirmation("TRANSFER", state, 12),
            "TRANSFER octo/source TO octo/target PROJECT octo#3 COUNT 12",
        )

    def test_milestone_key_requires_matching_due_date(self):
        first = {"title": "Release", "due_on": "2026-10-01T00:00:00Z"}
        second = {"title": "release", "due_on": "2026-10-02T00:00:00Z"}
        self.assertNotEqual(MODULE.milestone_key(first), MODULE.milestone_key(second))

    def test_read_only_title_field_is_not_snapshotted(self):
        values = MODULE.normalize_field_values(
            [
                {
                    "__typename": "ProjectV2ItemFieldTextValue",
                    "text": "Issue title",
                    "field": {"id": "TITLE", "name": "Title", "dataType": "TITLE"},
                },
                {
                    "__typename": "ProjectV2ItemFieldTextValue",
                    "text": "Writable text",
                    "field": {"id": "TEXT", "name": "Notes", "dataType": "TEXT"},
                },
            ]
        )
        self.assertEqual([value["field_id"] for value in values], ["TEXT"])

    def test_transfer_groups_include_recursive_descendants(self):
        items = [
            project_item(10, "- **Manifest ID**: E1-F1", ["type:feature"]),
            project_item(11, "- **Manifest ID**: E1-F1-S1", ["type:story"], parent_id="ISSUE-10"),
            project_item(12, "- **Manifest ID**: E1-F1-S1-T1", ["type:story"], parent_id="ISSUE-11"),
        ]
        selected = MODULE.select_issues(items, "octo/source", include_all=False)
        groups = MODULE.transfer_groups(selected)
        self.assertEqual(
            [[issue["original_number"] for issue in group] for group in groups],
            [[10, 11, 12]],
        )

    def test_backup_verification_detects_tampering(self):
        state = {
            "source": "octo/source",
            "project": {"id": "PROJECT"},
            "issues": [{"id": "ISSUE-1", "original_number": 1}],
        }
        artifact = {
            "checkpoint": {"id": "ISSUE-1"},
            "issue": {"node_id": "ISSUE-1", "number": 1},
            "comments": [],
            "timeline": [],
            "reactions": {"issue": [], "comments": {}},
        }
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory)
            issue_path = backup / "issues" / "000001.json"
            MODULE.atomic_write(issue_path, artifact)
            manifest = {
                "schema": MODULE.BACKUP_VERSION,
                "source": "octo/source",
                "project": {"id": "PROJECT"},
                "issue_count": 1,
                "inventory": [{"id": "ISSUE-1", "path": "issues/000001.json"}],
                "files": [
                    {
                        "path": "issues/000001.json",
                        "sha256": MODULE.sha256_file(issue_path),
                    }
                ],
            }
            MODULE.atomic_write(backup / "manifest.json", manifest)
            self.assertEqual(MODULE.verify_backup(backup, state), [])
            issue_path.write_text(json.dumps({"tampered": True}), encoding="utf-8")
            self.assertEqual(
                MODULE.verify_backup(backup, state),
                ["checksum mismatch: issues/000001.json"],
            )

    def test_backup_verification_rejects_path_escape(self):
        state = {
            "source": "octo/source",
            "project": {"id": "PROJECT"},
            "issues": [{"id": "ISSUE-1", "original_number": 1}],
        }
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory)
            manifest = {
                "schema": MODULE.BACKUP_VERSION,
                "source": "octo/source",
                "project": {"id": "PROJECT"},
                "issue_count": 1,
                "inventory": [{"id": "ISSUE-1", "path": "../issue.json"}],
                "files": [{"path": "../issue.json", "sha256": "invalid"}],
            }
            MODULE.atomic_write(backup / "manifest.json", manifest)
            failures = MODULE.verify_backup(backup, state)
            self.assertIn("Backup manifest contains an unsafe path: ../issue.json", failures)

    def test_backup_verification_checks_recorded_manifest_checksum(self):
        state = {
            "source": "octo/source",
            "project": {"id": "PROJECT"},
            "issues": [],
        }
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory)
            manifest_path = backup / "manifest.json"
            MODULE.atomic_write(
                manifest_path,
                {
                    "schema": MODULE.BACKUP_VERSION,
                    "source": "octo/source",
                    "project": {"id": "PROJECT"},
                    "issue_count": 0,
                    "inventory": [],
                    "files": [],
                },
            )
            state["backup"] = {
                "path": str(backup),
                "manifest_sha256": MODULE.sha256_file(manifest_path),
            }
            self.assertEqual(MODULE.verify_backup(backup, state), [])
            MODULE.atomic_write(
                manifest_path,
                {
                    "schema": MODULE.BACKUP_VERSION,
                    "source": "octo/source",
                    "project": {"id": "PROJECT"},
                    "issue_count": 0,
                    "inventory": [],
                    "files": [],
                    "modified": True,
                },
            )
            self.assertIn(
                "manifest checksum does not match the checkpoint",
                MODULE.verify_backup(backup, state),
            )


if __name__ == "__main__":
    unittest.main()
