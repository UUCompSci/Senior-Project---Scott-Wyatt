# Code Review

2 finding(s). Heuristic checks can produce false positives and do not replace human review.

## [High] Dynamic code execution
- Confidence: Medium
- Location: `generator.py:33`
- Rule: `BUG002`
- Evidence: `equals = eval(equation)`
- Recommendation: Avoid evaluating input as code; use a constrained parser or explicit dispatch.

## [Medium] No test files detected
- Confidence: Low
- Location: `.`
- Rule: `TEST001`
- Evidence: `Scanned 3 source files; no conventional test directory or test-named file was found.`
- Recommendation: Add automated tests for critical behavior and configure the test runner in the project build.
