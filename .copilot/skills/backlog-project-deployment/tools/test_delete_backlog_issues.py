import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("delete_backlog_issues.py")
SPEC = importlib.util.spec_from_file_location("delete_backlog_issues", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(MODULE)


def project_item(number, body, labels, repository="trniel_microsoft/gh-project-creator", parent=None):
    return {
        "id": f"ITEM-{number}",
        "content": {
            "id": f"ISSUE-{number}",
            "number": number,
            "title": f"Issue {number}",
            "url": f"https://example.test/issues/{number}",
            "body": body,
            "repository": {"nameWithOwner": repository},
            "labels": {"nodes": [{"name": label} for label in labels]},
            "parent": {"id": parent} if parent else None,
        },
    }


class DeleteBacklogIssuesTests(unittest.TestCase):
    def test_manifest_marker_is_sufficient(self):
        self.assertTrue(MODULE.is_deployment_managed("- **Manifest ID**: E1-F1", []))

    def test_source_marker_requires_backlog_label(self):
        body = "- **Source ID**: FR-001"
        self.assertTrue(MODULE.is_deployment_managed(body, ["type:feature"]))
        self.assertFalse(MODULE.is_deployment_managed(body, ["bug"]))

    def test_selection_filters_repository_and_unmanaged_items(self):
        items = [
            project_item(1, "- **Manifest ID**: E1-F1", ["type:feature"]),
            project_item(2, "ordinary issue", ["bug"]),
            project_item(3, "- **Manifest ID**: E1-F2", ["type:feature"], repository="other/repo"),
        ]
        selected = MODULE.select_backlog_issues(items, "trniel_microsoft/gh-project-creator")
        self.assertEqual([issue.number for issue in selected], [1])

    def test_selection_orders_children_before_parents(self):
        items = [
            project_item(10, "- **Manifest ID**: E1-F1", ["type:feature"]),
            project_item(11, "- **Manifest ID**: E1-F1-S1", ["type:story"], parent="ISSUE-10"),
        ]
        selected = MODULE.select_backlog_issues(items, "trniel_microsoft/gh-project-creator")
        self.assertEqual([issue.number for issue in selected], [11, 10])

    def test_confirmation_is_bound_to_target(self):
        self.assertEqual(
            MODULE.confirmation_value("trniel_microsoft", "gh-project-creator", 3),
            "DELETE trniel_microsoft/gh-project-creator PROJECT 3",
        )


if __name__ == "__main__":
    unittest.main()