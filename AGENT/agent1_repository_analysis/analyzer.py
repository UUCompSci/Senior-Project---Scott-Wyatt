"""Technology, structure, and architecture summaries for unfamiliar repos."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import re

from AGENT.shared.repository import RepositoryScan, repository_source, scan_repository


def analyze_repository(root: Path) -> dict[str, object]:
    scan = scan_repository(root)
    names = {path.name.lower() for path in scan.files}
    relative_files = [scan.relative(path) for path in scan.files]
    all_text = "\n".join(
        scan.read_text(path) for path in scan.files
        if path.name.lower() in {"pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "package.json", "pyproject.toml", "requirements.txt"}
    )
    languages = Counter(path.suffix.lower() for path in scan.files)
    language_names = {
        ".java": "Java", ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
        ".ts": "TypeScript", ".tsx": "TypeScript", ".go": "Go", ".cs": "C#",
        ".kt": "Kotlin", ".rb": "Ruby", ".php": "PHP", ".rs": "Rust",
    }
    detected_languages = sorted({language_names[suffix] for suffix in languages if suffix in language_names})

    technologies: list[str] = []
    if "pom.xml" in names:
        technologies.append("Maven")
    if names & {"build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"}:
        technologies.append("Gradle")
    if re.search(r"spring-boot|org\.springframework\.boot", all_text, re.IGNORECASE):
        technologies.append("Spring Boot")
    java_version = re.search(r"(?:<maven\.compiler\.(?:release|source)>|<java\.version>)([^<]+)", all_text, re.IGNORECASE)
    if java_version:
        technologies.append(f"Java {java_version.group(1).strip()}")
    if re.search(r"spring-boot-starter-web-services|javax\.jws|jakarta\.jws|@WebService", all_text, re.IGNORECASE):
        technologies.append("SOAP/XML")
    if re.search(r"@RestController|@GetMapping|spring-boot-starter-web|openapi|swagger", all_text, re.IGNORECASE):
        technologies.append("REST/OpenAPI")
    for label, pattern in (
        ("PostgreSQL", r"postgresql"), ("MySQL", r"mysql"), ("MongoDB", r"mongodb"),
        ("H2", r"com\.h2database|h2database"), ("JUnit", r"junit"),
        ("TestNG", r"testng"), ("pytest", r"pytest"),
    ):
        if re.search(pattern, all_text, re.IGNORECASE):
            technologies.append(label)

    top_level = sorted({part.split("/")[0] for part in relative_files if "/" in part})
    key_files = sorted(
        name for name in relative_files
        if Path(name).name.lower() in {"readme.md", "pom.xml", "build.gradle", "build.gradle.kts", "package.json", "pyproject.toml", "requirements.txt", "dockerfile", "compose.yaml", "docker-compose.yml"}
        and (Path(name).name.lower() != "readme.md" or len(Path(name).parts) == 1)
    )
    test_files = [name for name in relative_files if re.search(r"(^|/)(tests?|__tests__)(/|$)|test_.*\.py$|.*test\.java$", name, re.IGNORECASE)]
    folder_purposes = {folder: _folder_purpose(folder) for folder in top_level}
    key_file_purposes = {name: _key_file_purpose(Path(name).name.lower()) for name in key_files}
    return {
        "root": str(scan.root),
        "file_count": len(scan.files),
        "skipped_files": scan.skipped_files,
        "languages": detected_languages,
        "technologies": sorted(set(technologies)),
        "top_level_folders": top_level,
        "folder_purposes": folder_purposes,
        "key_files": key_files,
        "key_file_purposes": key_file_purposes,
        "test_file_count": len(test_files),
        "architecture_summary": _architecture_summary(detected_languages, technologies, top_level, key_files),
    }


def _folder_purpose(folder: str) -> str:
    known = {
        "src": "Application or library source code.",
        "tests": "Automated test code.",
        "test": "Automated test code.",
        "docs": "Project documentation.",
        "scripts": "Developer and build helper scripts.",
        "resources": "Runtime configuration and non-code resources.",
        "AGENT": "Repository analysis, review, and change-agent packages.",
    }
    return known.get(folder, "Project-specific files; inspect its contents to determine its role.")


def _key_file_purpose(filename: str) -> str:
    known = {
        "readme.md": "Project overview and usage documentation.",
        "pom.xml": "Maven project configuration, dependencies, and build settings.",
        "build.gradle": "Gradle project configuration, dependencies, and build tasks.",
        "build.gradle.kts": "Gradle Kotlin DSL project configuration and build tasks.",
        "package.json": "Node.js package metadata, dependencies, and scripts.",
        "pyproject.toml": "Python project metadata and tool configuration.",
        "requirements.txt": "Pinned or declared Python dependencies.",
        "dockerfile": "Instructions for building a container image.",
        "compose.yaml": "Configuration for running multiple containerized services.",
        "docker-compose.yml": "Configuration for running multiple containerized services.",
    }
    return known.get(filename, "Project configuration or documentation.")


def _architecture_summary(languages: list[str], technologies: list[str], folders: list[str], key_files: list[str]) -> str:
    parts = []
    if languages:
        parts.append("Primary languages: " + ", ".join(languages) + ".")
    if technologies:
        parts.append("Detected tooling and frameworks: " + ", ".join(sorted(set(technologies))) + ".")
    if folders:
        parts.append("Top-level project areas: " + ", ".join(folders) + ".")
    if key_files:
        parts.append("Build and project entry points: " + ", ".join(key_files) + ".")
    return " ".join(parts) if parts else "No common language, build, or architecture markers were detected."


def _render_markdown(report: dict[str, object]) -> str:
    lines = ["# Repository Analysis", "", f"- Files scanned: {report['file_count']}", f"- Skipped files: {report['skipped_files']}", f"- Languages: {', '.join(report['languages']) or 'Not detected'}", f"- Technologies: {', '.join(report['technologies']) or 'Not detected'}", f"- Test files: {report['test_file_count']}", "", "## Structure", *[f"- `{folder}/`: {report['folder_purposes'][folder]}" for folder in report["top_level_folders"]], "", "## Key Files", *[f"- `{name}`: {report['key_file_purposes'][name]}" for name in report["key_files"]], "", "## Architecture", str(report["architecture_summary"])]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze a local or GitHub repository")
    parser.add_argument("source", help="Local directory or GitHub HTTPS/SSH URL")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    with repository_source(args.source) as root:
        report = analyze_repository(root)
    if args.format == "json":
        import json
        print(json.dumps(report, indent=2))
    else:
        print(_render_markdown(report), end="")


if __name__ == "__main__":
    main()