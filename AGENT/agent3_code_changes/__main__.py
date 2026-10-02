"""Command-line interface for proposing and applying code changes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .planner import ChangePlan, apply_approved_patch, create_change_plan


def main() -> None:
    parser = argparse.ArgumentParser(description="Plan a change or apply an approved patch in an isolated Git worktree")
    commands = parser.add_subparsers(dest="command", required=True)

    plan_parser = commands.add_parser("plan", help="Create a reviewable change plan JSON")
    plan_parser.add_argument("--request", required=True)
    plan_parser.add_argument("--file", action="append", default=[], dest="files")
    plan_parser.add_argument("--output", type=Path, default=Path("change-plan.json"))

    apply_parser = commands.add_parser("apply", help="Apply a supplied unified diff after approval")
    apply_parser.add_argument("--repository", type=Path, required=True)
    apply_parser.add_argument("--plan", type=Path, required=True)
    apply_parser.add_argument("--patch", type=Path, required=True)
    apply_parser.add_argument("--approve", action="store_true", help="Confirm that the user approved this patch")
    apply_parser.add_argument("--test", action="append", nargs="+", default=[], metavar="ARG", help="Test command and arguments; repeat for multiple commands")

    args = parser.parse_args()
    if args.command == "plan":
        plan = create_change_plan(args.request, args.files)
        args.output.write_text(plan.to_json() + "\n", encoding="utf-8")
        print(f"Plan written to {args.output} (risk: {plan.risk}; approval required: {plan.approval_required})")
        return

    data = json.loads(args.plan.read_text(encoding="utf-8"))
    plan = ChangePlan(
        request=data["request"],
        affected_files=tuple(data["affected_files"]),
        risk=data["risk"],
        approval_required=bool(data["approval_required"]),
        rationale=data["rationale"],
    )
    worktree = apply_approved_patch(
        args.repository,
        plan,
        args.patch.read_text(encoding="utf-8"),
        approved=args.approve,
        tests=tuple(tuple(command) for command in args.test),
    )
    print(f"Approved patch applied in isolated worktree: {worktree}")


if __name__ == "__main__":
    main()