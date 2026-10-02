"""Plan changes and apply explicitly approved patches in a Git worktree."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from pathlib import PurePosixPath
import re
import subprocess


@dataclass(frozen=True)
class ChangePlan:
    request: str
    affected_files: tuple[str, ...]
    risk: str
    approval_required: bool
    rationale: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def create_change_plan(request: str, affected_files: list[str] | tuple[str, ...]) -> ChangePlan:
    files = tuple(sorted(set(affected_files)))
    risk_terms = re.compile(r"security|auth|credential|database|migration|payment|deployment|production|permission|encryption", re.IGNORECASE)
    significant = len(files) > 2 or bool(risk_terms.search(request)) or any(
        re.search(r"(^|/)(migrations?|infra|deploy|security)(/|$)", name, re.IGNORECASE) for name in files
    )
    risk = "High" if significant else "Low"
    rationale = "Explicit approval is required for all patches. This change touches a sensitive area or multiple files." if significant else "Explicit approval is required for all patches. The proposed scope is limited; review the patch and test results before merging."
    return ChangePlan(request, files, risk, True, rationale)


def apply_approved_patch(
    repository: Path,
    plan: ChangePlan,
    patch: str,
    *,
    approved: bool,
    tests: tuple[tuple[str, ...], ...] = (),
) -> Path:
    """Apply a unified diff only after explicit approval, in a new Git worktree."""
    if not approved:
        raise PermissionError("Change application requires explicit user approval")
    if not patch.strip():
        raise ValueError("Patch is empty")
    repository = repository.resolve()
    top = _git(repository, "rev-parse", "--show-toplevel").stdout.strip()
    repository_root = Path(top).resolve()
    if repository_root != repository:
        raise ValueError("Provide the Git repository root, not a subdirectory")
    changed_paths = _patch_paths(repository, patch)
    planned_paths = {PurePosixPath(name.replace("\\", "/")) for name in plan.affected_files}
    if not changed_paths:
        raise ValueError("Patch does not describe any changed files")
    if changed_paths - planned_paths:
        unexpected = ", ".join(sorted(path.as_posix() for path in changed_paths - planned_paths))
        raise ValueError(f"Patch changes files outside the approved plan: {unexpected}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    slug = re.sub(r"[^a-z0-9]+", "-", plan.request.lower()).strip("-")[:32] or "change"
    branch = f"agent/{slug}-{stamp}"
    worktree_parent = repository.parent / f"{repository.name}-agent-worktrees"
    worktree_parent.mkdir(parents=True, exist_ok=True)
    worktree = worktree_parent / branch.replace("/", "-")
    _git(repository, "worktree", "add", "-b", branch, str(worktree))
    try:
        _git_input(worktree, patch, "apply", "--check", "-")
        _git_input(worktree, patch, "apply", "-")
        test_results = []
        for command in tests:
            if not command:
                raise ValueError("Test commands must not be empty")
            result = subprocess.run(command, cwd=worktree, capture_output=True, text=True, check=False)
            test_results.append((command, result.returncode, result.stdout + result.stderr))
            if result.returncode:
                break
        _write_report(worktree, plan, branch, test_results)
        if test_results and test_results[-1][1]:
            raise RuntimeError(f"A test command failed; worktree retained for inspection: {worktree}")
        return worktree
    except Exception:
        # Preserve the branch and worktree so a failed patch or test can be inspected.
        raise


def _git(cwd: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(["git", *arguments], cwd=cwd, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(arguments)} failed")
    return result


def _git_input(cwd: Path, data: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(["git", *arguments], cwd=cwd, input=data, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(arguments)} failed")
    return result


def _patch_paths(repository: Path, patch: str) -> set[PurePosixPath]:
    result = _git_input(repository, patch, "apply", "--numstat", "-")
    paths: set[PurePosixPath] = set()
    for line in result.stdout.splitlines():
        fields = line.split("\t", 2)
        if len(fields) != 3:
            raise ValueError("Could not safely determine all paths changed by the patch")
        path = PurePosixPath(fields[2])
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Patch contains an unsafe path: {path}")
        paths.add(path)
    return paths


def _write_report(worktree: Path, plan: ChangePlan, branch: str, test_results: list[tuple[tuple[str, ...], int, str]]) -> None:
    report_dir = worktree / "AGENT" / ".agent-changes"
    report_dir.mkdir(parents=True, exist_ok=True)
    lines = ["# Change Report", "", f"- Branch: `{branch}`", f"- Risk: {plan.risk}", f"- Request: {plan.request}", f"- Approval required: {plan.approval_required}", "", "## Planned Files", *[f"- `{name}`" for name in plan.affected_files], "", "## Validation"]
    if test_results:
        for command, code, output in test_results:
            lines.extend([f"- `{' '.join(command)}`: {'passed' if code == 0 else 'failed'} (exit {code})"])
            if output.strip():
                lines.extend(["", "```text", output.strip()[-4000:], "```"])
    else:
        lines.append("- No test commands were provided.")
    (report_dir / f"{branch.replace('/', '-')}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")