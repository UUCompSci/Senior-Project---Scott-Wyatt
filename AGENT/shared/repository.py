"""Bounded local/GitHub repository access and file scanning."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Iterator
from urllib.parse import urlparse


IGNORED_DIRECTORIES = {
    ".git", ".hg", ".svn", ".idea", ".vscode", "node_modules",
    "vendor", "dist", "build", "target", "out", "coverage",
    ".venv", "venv", "__pycache__", ".pytest_cache",
}
IGNORED_SUFFIXES = {".class", ".jar", ".war", ".pyc", ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip"}
MAX_FILES = 20_000
MAX_FILE_BYTES = 1_000_000


@dataclass(frozen=True)
class RepositoryScan:
    """A bounded inventory of readable source and configuration files."""

    root: Path
    files: tuple[Path, ...]
    skipped_files: int

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def read_text(self, path: Path) -> str:
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                return ""
            return path.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            return ""


@dataclass
class RepositorySource:
    """Context manager resolving a local path or shallow GitHub checkout."""

    source: str
    _temporary: tempfile.TemporaryDirectory[str] | None = None
    root: Path | None = None

    def __enter__(self) -> Path:
        candidate = Path(self.source).expanduser()
        if candidate.exists():
            if not candidate.is_dir():
                raise ValueError(f"Repository path is not a directory: {candidate}")
            self.root = candidate.resolve()
            return self.root

        parsed = urlparse(self.source)
        is_github_https = parsed.scheme == "https" and parsed.hostname == "github.com"
        is_github_ssh = self.source.startswith("git@github.com:")
        if not (is_github_https or is_github_ssh):
            raise ValueError("Source must be an existing directory or a GitHub URL")

        self._temporary = tempfile.TemporaryDirectory(prefix="repo-agent-")
        target = Path(self._temporary.name) / "repository"
        result = subprocess.run(
            ["git", "clone", "--depth", "1", "--", self.source, str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode:
            self._temporary.cleanup()
            self._temporary = None
            raise RuntimeError(f"GitHub clone failed: {result.stderr.strip()}")
        self.root = target
        return target

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        if self._temporary is not None:
            self._temporary.cleanup()


def scan_repository(root: Path) -> RepositoryScan:
    """List text-sized files while pruning common generated/dependency paths."""
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"Repository path is not a directory: {root}")

    files: list[Path] = []
    skipped = 0
    for current, directories, filenames in os.walk(root, followlinks=False):
        directories[:] = sorted(
            name for name in directories
            if name not in IGNORED_DIRECTORIES
        )
        for filename in sorted(filenames):
            path = Path(current) / filename
            try:
                if path.is_symlink() or path.suffix.lower() in IGNORED_SUFFIXES or path.stat().st_size > MAX_FILE_BYTES:
                    skipped += 1
                    continue
            except OSError:
                skipped += 1
                continue
            files.append(path)
            if len(files) >= MAX_FILES:
                return RepositoryScan(root, tuple(files), skipped + 1)
    return RepositoryScan(root, tuple(files), skipped)


@contextmanager
def repository_source(source: str) -> Iterator[Path]:
    """Resolve and clean up a repository source in one context manager."""
    with RepositorySource(source) as root:
        yield root