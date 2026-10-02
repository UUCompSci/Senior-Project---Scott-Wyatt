# Agent 3: Code Changes

Prepares a risk-rated change plan and applies a user-supplied unified diff in a separate Git worktree after explicit approval. It can run test commands in that worktree and writes a Markdown change report there. This agent does not generate or edit the proposed patch itself; inspect the plan and patch before approving.

## Create a plan

From the repository root, with Python 3.11 or later:

```powershell
python -m AGENT.agent3_code_changes plan `
  --request "Update the login flow" `
  --file src/login.py `
  --output change-plan.json
```

Provide `--file` once for every file that the proposed patch is allowed to change. Sensitive requests and wider changes are marked high risk. All patch applications require explicit approval, regardless of the risk rating.

## Apply an approved patch

```powershell
python -m AGENT.agent3_code_changes apply `
  --repository . `
  --plan change-plan.json `
  --patch proposed.patch `
  --approve `
  --test python -m unittest discover -s tests
```

The repository must be a Git repository root. The patch is rejected if it changes paths not listed in the plan. A new branch and worktree are created in a sibling `*-agent-worktrees` directory, leaving the original checkout unchanged. Test commands run in the worktree; pass each command as arguments rather than a shell string. Failed patch applications and tests leave the worktree available for inspection. Successful runs place a report under `AGENT/.agent-changes` in that worktree.

The Python API is `create_change_plan(request, affected_files)` and `apply_approved_patch(repository, plan, patch, approved=..., tests=...)`.
