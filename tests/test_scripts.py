import importlib.util
import hashlib
import json
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "preserve-and-deploy-windows-app" / "scripts"


def load_script(name: str):
    path = SCRIPTS / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class InspectProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_script("inspect_project")

    def test_parse_port_mappings_rejects_duplicate_ports(self):
        with self.assertRaisesRegex(ValueError, "duplicate port"):
            self.module.validate_port_contract(
                ["portal=5186"], ["api=5186"], require_frontend=True
            )

    def test_parse_port_mappings_supports_none_only_for_backend(self):
        result = self.module.validate_port_contract(
            ["portal=5186"], ["api=3015", "worker=none"], require_frontend=True
        )
        self.assertEqual(result["frontend"], {"portal": 5186})
        self.assertEqual(result["backend"], {"api": 3015, "worker": None})

        with self.assertRaisesRegex(ValueError, "frontend.*none"):
            self.module.validate_port_contract(
                ["portal=none"], ["api=3015"], require_frontend=True
            )

    def test_windows_application_name_is_not_silently_sanitized(self):
        with self.assertRaisesRegex(ValueError, "Windows directory"):
            self.module.validate_application_name("bad:name")

    def test_inventory_is_read_only_and_marks_candidates_for_confirmation(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw) / "sample-app"
            root.mkdir()
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "package.json").write_text(
                json.dumps(
                    {
                        "name": "sample-app",
                        "scripts": {"build": "vite build", "start": "node server.js"},
                        "dependencies": {"vite": "1", "express": "1"},
                    }
                ),
                encoding="utf-8",
            )
            (root / "deploy" / "legacy").mkdir(parents=True)
            (root / "deploy" / "legacy" / "web.config").write_text("legacy", encoding="utf-8")
            before = sorted(path.relative_to(root) for path in root.rglob("*") if ".git" not in path.parts)
            report = self.module.inspect(
                root,
                frontend_ports=["web=5186"],
                backend_ports=["api=3015"],
                explicit_application_name="sample-app",
            )
            after = sorted(path.relative_to(root) for path in root.rglob("*") if ".git" not in path.parts)

            self.assertEqual(before, after)
            self.assertEqual(report["applicationName"], "sample-app")
            self.assertTrue(report["componentCandidates"])
            self.assertTrue(report["ambiguities"])
            self.assertEqual(report["existingDeploymentFiles"], ["deploy/legacy/web.config"])

    def test_inventory_accepts_a_project_directory_without_git(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw) / "sample-app"
            root.mkdir()
            (root / "package.json").write_text(
                json.dumps({"name": "sample-app", "scripts": {"build": "vite build"}}),
                encoding="utf-8",
            )

            report = self.module.inspect(
                root,
                frontend_ports=["web=5186"],
                backend_ports=[],
                explicit_application_name="sample-app",
            )

            self.assertEqual(report["projectRoot"], str(root.resolve()))
            self.assertEqual(report["applicationName"], "sample-app")


class PrepareRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_script("prepare_runtime")

    def create_project(self, raw: str, *, initialize_git: bool = True):
        root = Path(raw) / "sample-app"
        root.mkdir()
        if initialize_git:
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(
                ["git", "-C", str(root), "config", "user.email", "test@example.invalid"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(root), "config", "user.name", "Test"], check=True
            )
        frontend = root / "build" / "frontend"
        backend = root / "build" / "backend"
        frontend.mkdir(parents=True)
        backend.mkdir(parents=True)
        (frontend / "index.html").write_text("<h1>ready</h1>", encoding="utf-8")
        (frontend / "app.js").write_text("console.log('ready')", encoding="utf-8")
        (backend / "server.js").write_text("console.log('server')", encoding="utf-8")
        (root / "tracked.txt").write_text("baseline", encoding="utf-8")
        if initialize_git:
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "baseline"], check=True)
        return root

    def valid_plan(self):
        return {
            "applicationName": "sample-app",
            "target": {
                "os": "Windows Server 2022",
                "architecture": "x64",
                "runtimes": {"node": "20.x", "pm2": "5.x"},
            },
            "build": {
                "commands": ["npm run build"],
                "validation": {"build": "passed", "tests": "passed"},
            },
            "frontends": [
                {
                    "name": "web",
                    "source": "build/frontend",
                    "port": 5186,
                    "bindingIp": "*",
                    "hostName": "",
                    "spa": True,
                    "proxies": [
                        {
                            "name": "api",
                            "pathPrefix": "/api",
                            "targetProcess": "api",
                            "websocket": False,
                        }
                    ],
                }
            ],
            "processes": [
                {
                    "name": "api",
                    "kind": "node",
                    "source": "build/backend",
                    "script": "server.js",
                    "interpreter": "node",
                    "args": [],
                    "listens": True,
                    "port": 3015,
                    "portBinding": {"type": "env", "name": "PORT"},
                    "environmentExample": {"PORT": "3015", "API_TOKEN": "<set-on-server>"},
                },
                {
                    "name": "worker",
                    "kind": "worker",
                    "source": "build/backend",
                    "script": "server.js",
                    "interpreter": "node",
                    "args": ["--worker"],
                    "listens": False,
                    "port": None,
                    "environmentExample": {},
                },
            ],
            "persistentDirectories": [
                {
                    "name": "uploads",
                    "serverPath": "C:/Procurement/Data/sample-app/uploads",
                    "purpose": "User uploads",
                }
            ],
            "excludedProcesses": [],
            "validation": {"preservation": "passed", "runtimeStart": "passed"},
        }

    def test_prepare_generates_runtime_manifest_configs_docs_and_checksums(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(self.valid_plan()), encoding="utf-8")

            result = self.module.prepare(root, plan_path)

            self.assertEqual(result["status"], "prepared")
            self.assertTrue((root / "deploy/runtime/frontend/index.html").is_file())
            self.assertTrue((root / "deploy/runtime/frontend/web.config").is_file())
            self.assertTrue((root / "deploy/runtime/backend/api/server.js").is_file())
            self.assertTrue((root / "deploy/runtime/backend/worker/server.js").is_file())
            self.assertTrue((root / "deploy/manifest.json").is_file())
            self.assertTrue((root / "deploy/checksums.sha256").is_file())
            self.assertTrue((root / "deploy/test_server_ports.ps1").is_file())
            for name in (
                "SERVER-PREREQUISITES.md",
                "IIS-SETUP.md",
                "UPDATE-AND-ROLLBACK.md",
                "RELEASE-REPORT.md",
            ):
                self.assertTrue((root / "deploy" / name).is_file(), name)

            web_config = (root / "deploy/runtime/frontend/web.config").read_text(encoding="utf-8")
            self.assertIn("127.0.0.1:3015", web_config)
            self.assertIn("index.html", web_config)
            ET.fromstring(web_config)
            ecosystem = (root / "ecosystem.config.cjs").read_text(encoding="utf-8")
            self.assertIn("__dirname", ecosystem)
            self.assertIn("api", ecosystem)
            self.assertIn("worker", ecosystem)
            self.assertNotIn(str(root), ecosystem)
            subprocess.run(["node", "--check", str(root / "ecosystem.config.cjs")], check=True)

            manifest = json.loads((root / "deploy/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["serverRoot"], "C:/Procurement/Apps/sample-app")
            self.assertEqual({item["name"] for item in manifest["processes"]}, {"api", "worker"})
            self.assertEqual(manifest["excludedProcesses"], [])
            release_report = (root / "deploy/RELEASE-REPORT.md").read_text(encoding="utf-8")
            self.assertIn("local preparation `READY`", release_report)
            self.assertIn("target-server checks remain pending", release_report)
            self.assertTrue(manifest["artifacts"])
            for artifact in manifest["artifacts"]:
                content = (root / artifact["path"]).read_bytes()
                self.assertEqual(hashlib.sha256(content).hexdigest(), artifact["sha256"])

    def test_prepare_accepts_a_project_directory_without_git(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw, initialize_git=False)
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(self.valid_plan()), encoding="utf-8")

            result = self.module.prepare(root, plan_path)

            self.assertEqual(result["status"], "prepared")
            manifest = json.loads((root / "deploy/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["source"]["versionControl"], "uninitialized")
            self.assertIsNone(manifest["source"]["commit"])
            self.assertIsNone(manifest["source"]["dirty"])

    def test_prepare_does_not_enforce_parent_repository_ignore_rules(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw, initialize_git=False)
            parent = Path(raw)
            subprocess.run(["git", "init", "-q", str(parent)], check=True)
            (parent / ".gitignore").write_text("sample-app/deploy/\n", encoding="utf-8")
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(self.valid_plan()), encoding="utf-8")

            result = self.module.prepare(root, plan_path)

            self.assertEqual(result["status"], "prepared")
            self.assertFalse((root / ".gitignore").exists())
            manifest = json.loads((root / "deploy/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["source"]["versionControl"], "parent-git")

    def test_prepare_rejects_application_name_mismatch(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            plan = self.valid_plan()
            plan["applicationName"] = "other-name"
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "applicationName"):
                self.module.prepare(root, plan_path)

    def test_prepare_rejects_non_windows_target(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            plan = self.valid_plan()
            plan["target"]["os"] = "Linux"
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Windows"):
                self.module.prepare(root, plan_path)

    def test_prepare_rejects_duplicate_ports_and_real_secrets(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            plan = self.valid_plan()
            plan["processes"][0]["port"] = 5186
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate port"):
                self.module.prepare(root, plan_path)

            plan = self.valid_plan()
            plan["processes"][0]["environmentExample"]["API_TOKEN"] = "real-token-value"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "placeholder"):
                self.module.prepare(root, plan_path)

            plan = self.valid_plan()
            plan["processes"][0]["environmentExample"]["BAD\nNAME"] = "value"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid environment variable"):
                self.module.prepare(root, plan_path)

    def test_prepare_requires_user_confirmation_for_excluded_processes(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            plan = self.valid_plan()
            plan["excludedProcesses"] = [
                {"name": "legacy-worker", "reason": "Not needed", "userConfirmed": False}
            ]
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "userConfirmed"):
                self.module.prepare(root, plan_path)

    def test_prepare_requires_explicit_replace_for_existing_runtime(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(self.valid_plan()), encoding="utf-8")
            self.module.prepare(root, plan_path)
            with self.assertRaisesRegex(FileExistsError, "--replace"):
                self.module.prepare(root, plan_path)
            result = self.module.prepare(root, plan_path, replace=True)
            self.assertEqual(result["status"], "prepared")

    def test_prepare_reincludes_runtime_when_deploy_was_ignored(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            (root / ".gitignore").write_text("deploy/\n*.jar\n", encoding="utf-8")
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(self.valid_plan()), encoding="utf-8")

            result = self.module.prepare(root, plan_path)

            self.assertTrue(result["gitignoreUpdated"])
            check = subprocess.run(
                ["git", "-C", str(root), "check-ignore", "deploy/runtime/frontend/index.html"],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(check.returncode, 1, check.stdout + check.stderr)

    def test_prepare_blocks_unsafe_release_residue_before_install(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            (root / "build/frontend/app.js").write_text(
                "fetch('http://localhost:3015/api')", encoding="utf-8"
            )
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(self.valid_plan()), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unsafe release residue"):
                self.module.prepare(root, plan_path)
            self.assertFalse((root / "deploy/runtime").exists())

    def test_java_artifact_uses_stable_name_and_preserves_jvm_argument_order(self):
        with tempfile.TemporaryDirectory() as raw:
            root = self.create_project(raw)
            jar = root / "build" / "service-1.2.3.jar"
            jar.write_bytes(b"fake-fat-jar-for-packaging-test")
            plan = self.valid_plan()
            plan["frontends"] = []
            plan["processes"] = [
                {
                    "name": "api",
                    "kind": "java",
                    "source": "build/service-1.2.3.jar",
                    "artifactName": "app.jar",
                    "script": "app.jar",
                    "interpreter": "java",
                    "jvmArgs": ["-Xmx512m"],
                    "args": ["--spring.profiles.active=prod"],
                    "listens": True,
                    "port": 3015,
                    "portBinding": {"type": "env", "name": "SERVER_PORT"},
                    "environmentExample": {"SERVER_PORT": "3015"},
                }
            ]
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")

            self.module.prepare(root, plan_path)

            self.assertTrue((root / "deploy/runtime/backend/api/app.jar").is_file())
            ecosystem = (root / "ecosystem.config.cjs").read_text(encoding="utf-8")
            self.assertLess(ecosystem.index("-Xmx512m"), ecosystem.index("-jar"))
            self.assertLess(ecosystem.index("app.jar"), ecosystem.index("--spring.profiles.active=prod"))


class VerifyPreservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_script("verify_preservation")

    def test_verify_allows_deploy_layer_but_blocks_business_changes(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw) / "app"
            root.mkdir()
            (root / "business.py").write_text("print('original')", encoding="utf-8")
            baseline = Path(raw) / "baseline.json"
            self.module.capture(root, baseline)

            (root / "deploy/runtime").mkdir(parents=True)
            (root / "deploy/runtime/artifact.txt").write_text("ok", encoding="utf-8")
            clean_report = self.module.verify(root, baseline)
            self.assertEqual(clean_report["status"], "passed")

            (root / "business.py").write_text("print('changed')", encoding="utf-8")
            changed_report = self.module.verify(root, baseline)
            self.assertEqual(changed_report["status"], "blocked")
            self.assertEqual(changed_report["modified"], ["business.py"])

    def test_verify_reports_probable_moves(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw) / "app"
            root.mkdir()
            (root / "old.txt").write_text("same", encoding="utf-8")
            baseline = Path(raw) / "baseline.json"
            self.module.capture(root, baseline)
            (root / "old.txt").rename(root / "new.txt")

            report = self.module.verify(root, baseline)
            self.assertEqual(report["status"], "blocked")
            self.assertEqual(report["probableMoves"], [{"from": "old.txt", "to": "new.txt"}])

    def test_scan_release_flags_localhost_absolute_paths_and_secrets(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "bad.js").write_text(
                "const api='http://localhost:3015'; const token='secret-value-123'; "
                "const p='/Users/developer/project';",
                encoding="utf-8",
            )
            report = self.module.scan_release(root)
            kinds = {finding["kind"] for finding in report["findings"]}
            self.assertEqual(report["status"], "blocked")
            self.assertTrue({"localhost", "developer-absolute-path", "possible-secret"}.issubset(kinds))


class PowerShellPortGateTests(unittest.TestCase):
    def test_port_gate_reports_owner_details_without_terminating_processes(self):
        script = (SCRIPTS / "test_server_ports.ps1").read_text(encoding="utf-8")
        self.assertIn("Get-NetTCPConnection", script)
        self.assertIn("Win32_Process", script)
        self.assertIn("CommandLine", script)
        self.assertIn("BeforeUpdate", script)
        self.assertIn("AfterStart", script)
        self.assertNotIn("Stop-Process", script)


class SkillStructureTests(unittest.TestCase):
    def test_required_portable_skill_files_exist(self):
        skill = REPO_ROOT / "skills" / "preserve-and-deploy-windows-app"
        required = [
            "SKILL.md",
            "scripts/inspect_project.py",
            "scripts/prepare_runtime.py",
            "scripts/verify_preservation.py",
            "scripts/test_server_ports.ps1",
            "references/preservation-contract.md",
            "references/frontend-adapters.md",
            "references/java-adapter.md",
            "references/node-adapter.md",
            "references/python-adapter.md",
            "references/windows-iis-pm2.md",
            "assets/web.config.template",
            "assets/ecosystem.config.cjs.template",
            "assets/manifest.schema.json",
        ]
        self.assertEqual([name for name in required if not (skill / name).is_file()], [])

    def test_frontmatter_matches_published_contract(self):
        content = (
            REPO_ROOT / "skills/preserve-and-deploy-windows-app/SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---\nname: preserve-and-deploy-windows-app\n"))
        self.assertIn("license: Apache-2.0\n---\n", content)
        self.assertNotIn("Codex tool", content)
        self.assertNotIn("Copilot tool", content)


if __name__ == "__main__":
    unittest.main()
