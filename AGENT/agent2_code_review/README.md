# Agent 2: Code Review

Runs a small set of deterministic source checks and reports findings with severity, confidence, location, evidence, and a recommendation. Current checks include possible hard-coded credentials, disabled TLS verification, `shell=True`, dynamic `eval`/`exec`, Java `Runtime.exec`, and the absence of conventionally named test files.

## Run

From the repository root, with Python 3.11 or later:

```powershell
python -m AGENT.agent2_code_review .
python -m AGENT.agent2_code_review C:\path\to\repository --format json
python -m AGENT.agent2_code_review https://github.com/owner/repository
```

The source can be a local directory or a GitHub HTTPS/SSH URL. Git must be installed to scan GitHub URLs. Private repositories need Git credentials available to the Git client.

## Limitations

These pattern checks are an MVP, not a comprehensive security audit or AI-based code review. They can miss issues and produce false positives. Findings should be validated by a developer. Potential credential values are redacted from finding evidence, but review output may still reveal source paths and surrounding non-secret code.

The Python API is `review_repository(root: Path)`, which returns `Finding` records. Severity and confidence reflect the configured heuristic, not a measured exploitability score.
