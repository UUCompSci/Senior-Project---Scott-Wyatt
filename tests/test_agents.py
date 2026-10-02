from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from AGENT.agent1_repository_analysis import analyze_repository
from AGENT.agent2_code_review import review_repository
from AGENT.agent3_code_changes import apply_approved_patch, create_change_plan
from AGENT.shared.repository import scan_repository


class RepositoryAgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name: str, content: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def test_scanner_ignores_generated_directories(self):
        self.write("src/Main.java", "class Main {}")
        self.write("target/Generated.java", "class Generated {}")
        result = scan_repository(self.root)
        self.assertEqual(["src/Main.java"], [result.relative(path) for path in result.files])

    def test_analyzer_detects_java_stack_and_tests(self):
        self.write("pom.xml", "<project><java.version>21</java.version><artifactId>spring-boot-starter-web</artifactId></project>")
        self.write("src/main/java/App.java", "class App {}")
        self.write("src/test/java/AppTest.java", "class AppTest {}")
        report = analyze_repository(self.root)
        self.assertIn("Java", report["languages"])
        self.assertIn("Maven", report["technologies"])
        self.assertIn("Java 21", report["technologies"])
        self.assertEqual(1, report["test_file_count"])
        self.assertIn("Maven project configuration", report["key_file_purposes"]["pom.xml"])

    def test_reviewer_reports_risky_code_with_ratings(self):
        self.write("src/app.py", "import subprocess\nsubprocess.run(command, shell=True)\n")
        findings = review_repository(self.root)
        finding = next(item for item in findings if item.rule_id == "BUG001")
        self.assertEqual("High", finding.severity)
        self.assertEqual("High", finding.confidence)

    def test_reviewer_ignores_rule_definition_literals(self):
        project_root = Path(__file__).resolve().parents[1]
        findings = review_repository(project_root)
        self.assertFalse(any(item.rule_id == "BUG001" and item.path.endswith("reviewer.py") for item in findings))

    def test_reviewer_redacts_possible_credentials(self):
        self.write("src/config.py", 'api_key = "top-secret-value-123"\n')
        findings = review_repository(self.root)
        finding = next(item for item in findings if item.rule_id == "SEC001")
        self.assertNotIn("top-secret-value-123", finding.evidence)
        self.assertIn("<redacted>", finding.evidence)

    def test_change_plan_requires_approval_for_sensitive_work(self):
        plan = create_change_plan("Update database migration", ["migrations/V2.sql"])
        self.assertEqual("High", plan.risk)
        self.assertTrue(plan.approval_required)

    def test_change_application_refuses_without_approval(self):
        plan = create_change_plan("Update a small function", ["app.py"])
        with self.assertRaises(PermissionError):
            apply_approved_patch(self.root, plan, "diff", approved=False)

    @unittest.skipUnless(shutil.which("git"), "Git is required for worktree integration test")
    def test_approved_patch_runs_in_isolated_worktree(self):
        repository = self.root / "repo"
        repository.mkdir()
        subprocess.run(["git", "init", str(repository)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repository), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repository), "config", "user.name", "Repository Agent Test"], check=True)
        (repository / "hello.txt").write_text("before\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repository), "add", "hello.txt"], check=True)
        subprocess.run(["git", "-C", str(repository), "commit", "-m", "initial"], check=True, capture_output=True)
        patch = "--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-before\n+after\n"
        plan = create_change_plan("Update hello", ["hello.txt"])

        worktree = apply_approved_patch(repository, plan, patch, approved=True)

        self.assertEqual("after\n", (worktree / "hello.txt").read_text(encoding="utf-8"))
        self.assertEqual("before\n", (repository / "hello.txt").read_text(encoding="utf-8"))

    @unittest.skipUnless(shutil.which("git"), "Git is required for worktree integration test")
    def test_patch_cannot_change_files_outside_approved_plan(self):
        repository = self.root / "repo"
        repository.mkdir()
        subprocess.run(["git", "init", str(repository)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repository), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repository), "config", "user.name", "Repository Agent Test"], check=True)
        (repository / "hello.txt").write_text("before\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repository), "add", "hello.txt"], check=True)
        subprocess.run(["git", "-C", str(repository), "commit", "-m", "initial"], check=True, capture_output=True)
        patch = "--- a/hello.txt\n+++ b/hello.txt\n@@ -1 +1 @@\n-before\n+after\n"
        plan = create_change_plan("Update hello", ["another.txt"])

        with self.assertRaisesRegex(ValueError, "outside the approved plan"):
            apply_approved_patch(repository, plan, patch, approved=True)
        self.assertEqual("before\n", (repository / "hello.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()