from pathlib import Path
import tempfile
import unittest

from AGENT.web_gui.server import (
    _is_local_origin,
    _parse_multipart,
    _safe_upload_path,
    run_agent,
)


class WebGuiTests(unittest.TestCase):
    def test_analysis_agent_returns_repository_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.py").write_text("print('hello')\n", encoding="utf-8")

            response = run_agent("analysis", root, {})

        self.assertEqual("analysis", response["agent"])
        self.assertEqual(["Python"], response["result"]["languages"])
        self.assertEqual(1, response["result"]["file_count"])

    def test_change_plan_requires_request_and_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            with self.assertRaisesRegex(ValueError, "Request is required"):
                run_agent("change-plan", root, {"affected_files": ["src/app.py"]})
            with self.assertRaisesRegex(ValueError, "at least one affected file"):
                run_agent("change-plan", root, {"request": "Improve validation", "affected_files": []})

    def test_change_apply_requires_explicit_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(PermissionError, "Explicit approval"):
                run_agent("change-apply", Path(directory), {
                    "request": "Change a file",
                    "affected_files": ["app.py"],
                    "patch": "diff",
                    "approved": False,
                })

    def test_uploaded_repository_cannot_apply_patch(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "local Git repository path"):
                run_agent("change-apply", Path(directory), {
                    "request": "Change a file",
                    "affected_files": ["app.py"],
                    "patch": "diff",
                    "approved": True,
                    "uploaded_repository": True,
                })

    def test_upload_path_rejects_traversal_and_accepts_nested_files(self):
        self.assertEqual(Path("src/app.py"), _safe_upload_path("src/app.py"))
        with self.assertRaisesRegex(ValueError, "Unsafe uploaded file path"):
            _safe_upload_path("../outside.txt")
        with self.assertRaisesRegex(ValueError, "Unsafe uploaded file path"):
            _safe_upload_path("C:\\outside.txt")

    def test_multipart_parser_reads_form_fields_and_relative_file_paths(self):
        boundary = "repo-agent-boundary"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="agent"\r\n\r\n'
            "analysis\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="affected_files"\r\n\r\n'
            '["src/app.py"]\r\n'
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="files"; filename="repo/src/app.py"\r\n'
            "Content-Type: text/plain\r\n\r\n"
            "print('hello')\r\n"
            f"--{boundary}--\r\n"
        ).encode()

        fields, files = _parse_multipart(f"multipart/form-data; boundary={boundary}", body)

        self.assertEqual("analysis", fields["agent"])
        self.assertEqual(["src/app.py"], fields["affected_files"])
        self.assertEqual([("repo/src/app.py", b"print('hello')")], files)

    def test_origin_must_match_local_request_host_and_port(self):
        self.assertTrue(_is_local_origin("http://127.0.0.1:8000", "127.0.0.1:8000"))
        self.assertFalse(_is_local_origin("http://127.0.0.1:8001", "127.0.0.1:8000"))
        self.assertFalse(_is_local_origin("http://localhost:8000", "127.0.0.1:8000"))
        self.assertFalse(_is_local_origin("https://127.0.0.1:8000", "127.0.0.1:8000"))
        self.assertFalse(_is_local_origin("http://[::1", "127.0.0.1:8000"))


if __name__ == "__main__":
    unittest.main()
