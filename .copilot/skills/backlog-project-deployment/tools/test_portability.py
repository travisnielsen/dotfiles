import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml


SKILLS = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def delivery_manifest():
    return {
        "schema": 1,
        "ado_process": "Agile",
        "state_map": {
            state: ["backlog"]
            for state in ("New", "Active", "Resolved", "Closed", "Removed")
        },
        "epics": [{
            "id": "E1", "title": "Outcome", "outcome": "Deliver value",
            "layer": "unclassified", "evidence": ["projects/demo/input/requirements.md"],
            "features": [{
                "id": "E1-F1", "title": "Capability", "summary": "A capability",
                "layer": "unclassified", "evidence": ["projects/demo/input/requirements.md"],
                "stories": [{
                    "id": "E1-F1-S1", "title": "Behavior",
                    "layer": "unclassified", "acceptance_criteria": ["Behavior works"],
                    "evidence": ["projects/demo/input/requirements.md"],
                }],
            }],
        }],
    }


class PortabilityTests(unittest.TestCase):
    def run_tool(self, script, *args, cwd):
        return subprocess.run(
            [sys.executable, "-B", str(script), *map(str, args)],
            cwd=cwd, capture_output=True, text=True,
        )

    def test_delivery_schema_from_installed_symlink_in_other_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            installed = root / "installed"
            installed.symlink_to(SKILLS / "delivery-manifest-generation", target_is_directory=True)
            manifest = root / "delivery.yaml"
            manifest.write_text(yaml.safe_dump(delivery_manifest()), encoding="utf-8")
            script = installed / "tools" / "validate_delivery.py"
            result = self.run_tool(script, manifest, cwd=root)
            self.assertEqual(result.returncode, 0, result.stderr)

            data = delivery_manifest()
            data["epics"][0]["features"][0]["stories"][0]["id"] = "E2-F1-S1"
            manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
            result = self.run_tool(script, manifest, cwd=root)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("prefixed by parent", result.stderr)

    def test_catalog_schema_from_other_workspace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "test-catalog.yaml"
            data = {
                "schema": 1, "catalog": {"id": "demo", "title": "Tests"},
                "sources": [{"path": "tests.csv", "status": "parsed"}],
                "test_cases": [{
                    "id": "TC-001", "title": "Behavior works", "objective": "Verify behavior",
                    "steps": [{
                        "sequence": 1, "action": "Perform behavior",
                        "expected_results": ["Behavior succeeds"],
                    }],
                    "sources": [{"path": "tests.csv"}],
                }],
            }
            catalog.write_text(yaml.safe_dump(data), encoding="utf-8")
            script = SKILLS / "test-catalog-generation" / "tools" / "validate_test_catalog.py"
            result = self.run_tool(script, catalog, cwd=root)
            self.assertEqual(result.returncode, 0, result.stderr)

            data["test_cases"] = []
            catalog.write_text(yaml.safe_dump(data), encoding="utf-8")
            result = self.run_tool(
                script, catalog, cwd=root,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("INVALID", result.stderr)

    def test_deployment_helper_is_resolved_beside_installed_script(self):
        module = load_module("portable_deployer", TOOLS / "deploy_backlog_complete.py")
        deployer = object.__new__(module.GitHubDeployer)
        deployer.owner, deployer.repo, deployer.project_number = "owner", "repo", 1
        deployer.source_yaml = Path("projects/demo/output/delivery.yaml")
        deployer.stats = module.DeploymentStats()
        with patch.object(module.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "", "")
            self.assertTrue(deployer._ensure_epic_field_setup())
        command = run.call_args.args[0]
        self.assertEqual(Path(command[1]).resolve(), TOOLS / "ensure_epic_field.py")
        self.assertEqual(command[-1], str(deployer.source_yaml))

    def test_source_reference_is_relative_to_callers_workspace(self):
        module = load_module("portable_source_reference", TOOLS / "deploy_backlog_complete.py")
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            source = workspace / "projects" / "demo" / "output" / "delivery.yaml"
            with contextlib.chdir(workspace), \
                    patch.object(module.GitHubDeployer, "_verify_auth"), \
                    patch.object(module.GitHubDeployer, "_verify_project"), \
                    patch.object(module.GitHubDeployer, "_index_existing_issues"):
                deployer = module.GitHubDeployer("owner", "repo", 1, source)
            self.assertEqual(deployer.source_reference, "projects/demo/output/delivery.yaml")

    def test_manifest_required_before_any_github_access(self):
        for script in ("deploy_backlog_complete.py", "ensure_epic_field.py", "backfill_epic_values.py"):
            with self.subTest(script=script), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                result = self.run_tool(
                    TOOLS / script, "--owner", "owner", "--repo", "repo", "--project", "1",
                    cwd=root,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("--source-yaml", result.stderr)

    def test_dry_run_never_executes_mutations(self):
        module = load_module("portable_dry_run", TOOLS / "deploy_backlog_complete.py")
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "delivery.yaml"
            source.write_text(yaml.safe_dump(delivery_manifest()), encoding="utf-8")
            with patch.object(module.GitHubDeployer, "_verify_auth"), \
                    patch.object(module.GitHubDeployer, "_verify_project"), \
                    patch.object(module.GitHubDeployer, "_index_existing_issues"), \
                    patch.object(module.GitHubDeployer, "create_issue") as create_issue, \
                    patch.object(module.GitHubDeployer, "_ensure_epic_field_setup") as setup, \
                    contextlib.redirect_stdout(io.StringIO()):
                deployer = module.GitHubDeployer("owner", "repo", 1, source)
                self.assertTrue(deployer.deploy(dry_run=True))
            create_issue.assert_not_called()
            setup.assert_not_called()

    def test_epic_field_preview_does_not_create_or_update_fields(self):
        module = load_module("portable_epic_field", TOOLS / "ensure_epic_field.py")
        for field in (None, {"id": "FIELD", "options": []}):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "delivery.yaml"
                source.write_text(yaml.safe_dump(delivery_manifest()), encoding="utf-8")
                with patch.object(sys, "argv", [
                    "ensure_epic_field.py", "--owner", "owner", "--repo", "repo",
                    "--project", "1", "--source-yaml", str(source), "--dry-run",
                ]), patch.object(module, "get_project_info", return_value={
                    "project_id": "PROJECT", "project_title": "Example",
                    "project_owner_kind": "user", "epic_field": field,
                }), patch.object(module, "create_epic_field") as create, \
                        patch.object(module, "update_epic_field") as update, \
                        contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(module.main(), 0)
                    self.assertIn("[DRY RUN]", output.getvalue())
                create.assert_not_called()
                update.assert_not_called()

    def test_epic_backfill_preview_does_not_update_items(self):
        module = load_module("portable_epic_backfill", TOOLS / "backfill_epic_values.py")
        items = [{
            "id": "ITEM", "content": {
                "repository": {"nameWithOwner": "owner/repo"},
                "body": "- **Source ID**: E1-F1",
            },
            "fieldValueByName": None,
        }]
        with patch.object(sys, "argv", [
            "backfill_epic_values.py", "--owner", "owner", "--repo", "repo",
            "--project", "1", "--source-yaml", "delivery.yaml", "--dry-run",
        ]), patch.object(module, "load_epic_map", return_value={"E1-F1": "Outcome"}), \
                patch.object(module, "get_project_context", return_value=(
                    "PROJECT", "FIELD", {"Outcome": "OPTION"},
                )), patch.object(module, "list_project_items_with_content", return_value=items), \
                patch.object(module, "set_epic") as update, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(module.main(), 0)
            self.assertIn("proposed updates: 1", output.getvalue())
        update.assert_not_called()

    def test_legacy_entry_point_requires_an_existing_project_number(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_tool(
                TOOLS / "deploy_backlog.py", "--owner", "owner", "--repo", "repo",
                "--project", "New Project", "--source-yaml", "delivery.yaml",
                cwd=Path(directory),
            )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("invalid int value", result.stderr)


if __name__ == "__main__":
    unittest.main()
