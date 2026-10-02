# Agent 1: Repository Analysis

Scans a local repository or shallow-clones a GitHub repository, then summarizes detected languages, common frameworks and tools, top-level folders, key project files, and conventional test-file counts. It also generates a concise architecture overview. This agent uses deterministic file and configuration heuristics; it does not call an LLM.

## Run

From the repository root, with Python 3.11 or later:

```powershell
python -m AGENT.agent1_repository_analysis .
python -m AGENT.agent1_repository_analysis C:\path\to\repository --format json
python -m AGENT.agent1_repository_analysis https://github.com/owner/repository
```

The source can be a local directory or a GitHub HTTPS/SSH URL. Git must be installed to scan GitHub URLs. Private repositories need Git credentials available to the Git client.

## Scan boundaries

The shared scanner ignores common generated and dependency folders, binary file types, symbolic links, and files larger than 1 MB. It scans at most 20,000 files. Technology detection is based on common manifest names and recognizable configuration markers, so uncommon setups may be missed. Folder-purpose descriptions are conventions, not a semantic analysis of every file.

The Python API is `analyze_repository(root: Path)`, which returns a dictionary suitable for JSON serialization. The shared scanner is in `AGENT/shared`.
