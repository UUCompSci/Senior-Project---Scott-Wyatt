"""Focused heuristic checks with explicit severity and confidence ratings."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re

from AGENT.shared.repository import RepositoryScan, repository_source, scan_repository


@dataclass(frozen=True)
class Finding:
    rule_id: str
    title: str
    severity: str
    confidence: str
    path: str
    line: int | None
    evidence: str
    recommendation: str


RULES = (
    ("SEC001", "Possible hard-coded credential", "High", "Medium", re.compile(r"(?i)\b(api[_-]?key|secret|password|token)\b\s*[:=]\s*['\"][^'\"]{8,}['\"]"), "Move credentials to a secret store or environment configuration; rotate any real exposed value."),
    ("SEC002", "TLS certificate verification disabled", "High", "High", re.compile(r"(?i)\bverify\s*=\s*False\b"), "Keep certificate verification enabled and configure the trusted CA instead."),
    ("BUG001", "Subprocess invoked with shell=True", "High", "High", re.compile(r"\bshell\s*=\s*True\b"), "Pass an argument list without a shell, or strictly validate and quote untrusted input."),
    ("BUG002", "Dynamic code execution", "High", "Medium", re.compile(r"\b(eval|exec)\s*\("), "Avoid evaluating input as code; use a constrained parser or explicit dispatch."),
    ("SEC003", "Java Runtime.exec usage", "Medium", "Medium", re.compile(r"Runtime\.getRuntime\s*\(\s*\)\s*\.exec\s*\("), "Avoid constructing shell commands from user-controlled data; use safe argument APIs and validate inputs."),
)


def review_repository(root: Path) -> list[Finding]:
    scan = scan_repository(root)
    findings: list[Finding] = []
    source_count = 0
    has_tests = False
    for path in scan.files:
        relative = scan.relative(path)
        is_test = bool(re.search(r"(^|/)(tests?|__tests__)(/|$)|test_.*\.py$|.*test\.java$", relative, re.IGNORECASE))
        has_tests |= is_test
        if path.suffix.lower() not in {".py", ".java", ".js", ".jsx", ".ts", ".tsx", ".go", ".cs", ".php", ".rb"}:
            continue
        if not is_test:
            source_count += 1
        for line_number, line in enumerate(scan.read_text(path).splitlines(), start=1):
            if is_test:
                continue
            for rule_id, title, severity, confidence, pattern, recommendation in RULES:
                if pattern.search(line) and "re.compile(" not in line:
                    evidence = line.strip()[:240]
                    if rule_id == "SEC001":
                        evidence = re.sub(r"(?i)(\b(?:api[_-]?key|secret|password|token)\b\s*[:=]\s*)['\"][^'\"]*['\"]", r"\1<redacted>", evidence)
                    findings.append(Finding(rule_id, title, severity, confidence, relative, line_number, evidence, recommendation))
    if source_count and not has_tests:
        findings.append(Finding(
            "TEST001", "No test files detected", "Medium", "Low", ".", None,
            f"Scanned {source_count} source files; no conventional test directory or test-named file was found.",
            "Add automated tests for critical behavior and configure the test runner in the project build.",
        ))
    return findings


def _render_markdown(findings: list[Finding]) -> str:
    if not findings:
        return "# Code Review\n\nNo issues matched the configured checks. This is not proof that the repository is defect-free.\n"
    lines = ["# Code Review", "", f"{len(findings)} finding(s). Heuristic checks can produce false positives and do not replace human review.", ""]
    for finding in findings:
        location = f"{finding.path}:{finding.line}" if finding.line is not None else finding.path
        lines.extend([f"## [{finding.severity}] {finding.title}", f"- Confidence: {finding.confidence}", f"- Location: `{location}`", f"- Rule: `{finding.rule_id}`", f"- Evidence: `{finding.evidence}`", f"- Recommendation: {finding.recommendation}", ""])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Review source code for selected risky patterns")
    parser.add_argument("source", help="Local directory or GitHub HTTPS/SSH URL")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    with repository_source(args.source) as root:
        findings = review_repository(root)
    if args.format == "json":
        print(json.dumps([asdict(finding) for finding in findings], indent=2))
    else:
        print(_render_markdown(findings), end="")


if __name__ == "__main__":
    main()