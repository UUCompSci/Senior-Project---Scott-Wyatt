"""A small, loopback-only web interface for the repository agents."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path, PurePosixPath
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote, urlparse

from AGENT.agent1_repository_analysis import analyze_repository
from AGENT.agent2_code_review import review_repository
from AGENT.agent3_code_changes import apply_approved_patch, create_change_plan
from AGENT.shared.repository import repository_source


WEB_ROOT = Path(__file__).with_name("static")
MAX_REQUEST_BYTES = 60 * 1024 * 1024
MAX_UPLOAD_FILES = 5000


def run_agent(agent: str, root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Run one agent against an already-resolved repository root."""
    if agent == "analysis":
        return {"agent": agent, "result": analyze_repository(root)}
    if agent == "review":
        findings = review_repository(root)
        return {"agent": agent, "result": [asdict(finding) for finding in findings]}
    if agent == "change-plan":
        request = _required_text(payload, "request")
        files = _file_list(payload.get("affected_files"))
        plan = create_change_plan(request, files)
        return {"agent": agent, "result": json.loads(plan.to_json())}
    if agent == "change-apply":
        if payload.get("uploaded_repository"):
            raise ValueError("Applying a patch requires a local Git repository path.")
        if payload.get("approved") is not True:
            raise PermissionError("Explicit approval is required before applying a patch.")
        request = _required_text(payload, "request")
        files = _file_list(payload.get("affected_files"))
        plan = create_change_plan(request, files)
        patch = _required_text(payload, "patch")
        tests = _test_commands(payload.get("tests", []))
        worktree = apply_approved_patch(
            root, plan, patch, approved=True, tests=tests
        )
        return {"agent": agent, "result": {"worktree": str(worktree), "plan": json.loads(plan.to_json())}}
    raise ValueError(f"Unknown agent: {agent}")


def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key.replace('_', ' ').capitalize()} is required.")
    return value.strip()


def _file_list(value: Any) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError("Add at least one affected file to the change plan.")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError("Affected files must be non-empty paths.")
    return [item.strip() for item in value]


def _test_commands(value: Any) -> tuple[tuple[str, ...], ...]:
    if not isinstance(value, list):
        raise ValueError("Tests must be a list of argument arrays.")
    if any(not isinstance(command, list) or not command or any(not isinstance(arg, str) for arg in command) for command in value):
        raise ValueError("Each test command must be a non-empty array of strings.")
    return tuple(tuple(command) for command in value)


def _safe_upload_path(filename: str) -> Path:
    normalized = filename.replace("\\", "/")
    path = PurePosixPath(normalized)
    if not normalized or path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts) or ":" in path.parts[0]:
        raise ValueError(f"Unsafe uploaded file path: {filename}")
    return Path(*path.parts)


def _parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
    headers = (
        f"Content-Type: {content_type}\r\n"
        "MIME-Version: 1.0\r\n\r\n"
    ).encode("ascii")
    message = BytesParser(policy=policy.default).parsebytes(headers + body)
    if not message.is_multipart():
        raise ValueError("Expected multipart form data.")

    fields: dict[str, Any] = {}
    files: list[tuple[str, bytes]] = []
    for part in message.iter_parts():
        disposition = part.get_content_disposition()
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        content = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if disposition == "form-data" and filename is not None:
            files.append((unquote(filename), content))
        elif disposition == "form-data":
            value = content.decode(part.get_content_charset() or "utf-8")
            fields[name] = value
    for key in ("affected_files", "tests"):
        if key in fields:
            try:
                fields[key] = json.loads(fields[key])
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON in {key}.") from error
    if "approved" in fields:
        fields["approved"] = fields["approved"].lower() == "true"
    if "uploaded_repository" in fields:
        fields["uploaded_repository"] = fields["uploaded_repository"].lower() == "true"
    return fields, files


class AgentRequestHandler(BaseHTTPRequestHandler):
    server_version = "RepositoryAgents/1.0"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._send_json(200, {"ok": True})
            return
        if parsed.path in {"/", "/index.html"}:
            self._send_static("index.html", "text/html; charset=utf-8")
            return
        if parsed.path.startswith("/static/"):
            name = parsed.path.removeprefix("/static/")
            if name not in {"app.js", "styles.css"}:
                self.send_error(404)
                return
            content_type = "text/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8"
            self._send_static(name, content_type)
            return
        self.send_error(404)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/run":
            self.send_error(404)
            return
        if not _is_local_host(self.headers.get("Host", "")):
            self._send_json(403, {"error": "Requests must use the local interface."})
            return
        origin = self.headers.get("Origin")
        if origin and not _is_local_origin(origin, self.headers.get("Host", "")):
            self._send_json(403, {"error": "Cross-origin requests are not allowed."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_REQUEST_BYTES:
                raise ValueError("Request must be between 1 byte and 60 MB.")
            body = self.rfile.read(length)
            content_type = self.headers.get("Content-Type", "")
            if content_type.startswith("multipart/form-data"):
                payload, uploads = _parse_multipart(content_type, body)
            elif content_type.startswith("application/json"):
                payload = json.loads(body)
                uploads = []
                if not isinstance(payload, dict):
                    raise ValueError("Request body must be an object.")
            else:
                raise ValueError("Use JSON or multipart form data.")
            result = self._run_request(payload, uploads)
            self._send_json(200, result)
        except PermissionError as error:
            self._send_json(403, {"error": str(error)})
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:
            self._send_json(400, {"error": str(error)})
        except (RuntimeError, OSError) as error:
            self._send_json(422, {"error": str(error)})

    def _run_request(self, payload: dict[str, Any], uploads: list[tuple[str, bytes]]) -> dict[str, Any]:
        agent = payload.get("agent")
        if not isinstance(agent, str):
            raise ValueError("Choose an agent to run.")
        if uploads:
            if len(uploads) > MAX_UPLOAD_FILES:
                raise ValueError(f"A repository upload cannot exceed {MAX_UPLOAD_FILES} files.")
            with tempfile.TemporaryDirectory(prefix="repository-agent-upload-") as directory:
                root = Path(directory)
                for filename, content in uploads:
                    relative = _safe_upload_path(filename)
                    target = root / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
                payload["uploaded_repository"] = True
                return run_agent(agent, root, payload)

        source = payload.get("source")
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Enter a local repository path or GitHub URL, or drop a repository folder.")
        with repository_source(source.strip()) as root:
            return run_agent(agent, root, payload)

    def _send_static(self, filename: str, content_type: str) -> None:
        content = (WEB_ROOT / filename).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def _send_json(self, status: int, data: dict[str, Any]) -> None:
        content = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[web-gui] {self.address_string()} - {format % args}")


def _is_local_host(host: str) -> bool:
    try:
        hostname = urlparse(f"//{host}").hostname
    except ValueError:
        return False
    return hostname in {"127.0.0.1", "localhost", "::1"}


def _is_local_origin(origin: str, host: str) -> bool:
    try:
        parsed = urlparse(origin)
        request_host = urlparse(f"//{host}")
        origin_port = parsed.port or 80
        request_port = request_host.port or 80
    except ValueError:
        return False
    return (
        parsed.scheme == "http"
        and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        and parsed.hostname == request_host.hostname
        and origin_port == request_port
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local repository-agent web interface")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (defaults to loopback only)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "::1", "localhost"}:
        parser.error("The web interface must bind to localhost.")

    server = ThreadingHTTPServer((args.host, args.port), AgentRequestHandler)
    print(f"Scott's Advice: http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Scott's Advice.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
