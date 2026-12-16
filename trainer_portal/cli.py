"""Command-line interface for the AI Trainer & Agent Evaluation Micro-Task Portal."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from .consensus import build_leaderboard, compute_consensus, compute_trainer_stats
from .models import (
    EvaluationReview,
    ReviewVerdict,
    RubricDimension,
    RubricScore,
    TaskCategory,
    TaskStatus,
    TrainerTier,
)
from .rubric import compute_weighted_score, detect_automated_vs_human_mismatch
from .server import create_server
from .store import PortalStore, seed_demo_store


def _parse_dimension_scores(raw_pairs: List[str], rationale: str) -> dict[RubricDimension, RubricScore]:
    scores: dict[RubricDimension, RubricScore] = {}
    for item in raw_pairs:
        if "=" not in item:
            raise ValueError(f"Invalid score format '{item}'. Expected dimension=1..5.")
        key, val = item.split("=", 1)
        dim = RubricDimension(key.strip())
        score_int = int(val.strip())
        note = rationale if score_int <= 2 else ""
        scores[dim] = RubricScore(dimension=dim, score=score_int, rationale=note)
    return scores


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="trainer_portal",
        description="Human-in-the-loop micro-task portal for AI trainers evaluating coding agents.",
    )
    parser.add_argument(
        "--db",
        default="portal.db",
        help="Path to SQLite database file (default: portal.db).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("seed", help="Seed the database with realistic demo evaluation micro-tasks.")

    queue_p = sub.add_parser("queue", help="List micro-tasks in the evaluation queue.")
    queue_p.add_argument("--status", choices=[s.value for s in TaskStatus], default=None)
    queue_p.add_argument("--category", choices=[c.value for c in TaskCategory], default=None)
    queue_p.add_argument("--json", action="store_true", help="Output as JSON.")

    inspect_p = sub.add_parser("inspect", help="Inspect a micro-task submission and consensus.")
    inspect_p.add_argument("task_id", help="Task ID (e.g. MT-101).")

    rev_p = sub.add_parser("submit-review", help="Submit a trainer evaluation review.")
    rev_p.add_argument("--task-id", required=True)
    rev_p.add_argument("--trainer-id", required=True)
    rev_p.add_argument("--tier", choices=[t.value for t in TrainerTier], default=TrainerTier.JUNIOR.value)
    rev_p.add_argument(
        "--score",
        action="append",
        required=True,
        help="Dimension score as dimension=1..5 (repeat for all 5 dimensions).",
    )
    rev_p.add_argument("--verdict", required=True, choices=[v.value for v in ReviewVerdict])
    rev_p.add_argument("--time-spent", type=int, default=120)
    rev_p.add_argument("--confidence", type=float, default=0.9)
    rev_p.add_argument("--defect", action="append", default=[], help="Defect tag (repeatable).")
    rev_p.add_argument("--comment", default="", help="Written rationale / evaluation notes.")

    lb_p = sub.add_parser("leaderboard", help="Display coding agent evaluation leaderboard.")
    lb_p.add_argument("--json", action="store_true", help="Output as JSON.")

    stats_p = sub.add_parser("trainer-stats", help="Display calibration and earnings for a trainer.")
    stats_p.add_argument("trainer_id")

    srv_p = sub.add_parser("serve", help="Start the built-in REST API server.")
    srv_p.add_argument("--host", default="127.0.0.1")
    srv_p.add_argument("--port", type=int, default=8000)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = PortalStore(args.db)

    try:
        if args.command == "seed":
            count = seed_demo_store(store)
            print(f"Seeded {count} micro-tasks into {args.db}.")
            return 0

        if args.command == "queue":
            status = TaskStatus(args.status) if args.status else None
            category = TaskCategory(args.category) if args.category else None
            tasks = store.list_tasks(status=status, category=category)
            if args.json:
                print(json.dumps([t.to_dict() for t in tasks], indent=2))
                return 0
            if not tasks:
                print("No micro-tasks found. Run 'python -m trainer_portal seed' first.")
                return 0
            print(f"{'ID':<8} {'STATUS':<19} {'CATEGORY':<18} {'REVIEWS':<8} {'REWARD (IDR)':<14} TITLE")
            print("-" * 92)
            for t in tasks:
                rev_progress = f"{len(t.reviews)}/{t.required_reviews}"
                print(
                    f"{t.task_id:<8} {t.status.value:<19} {t.category.value:<18} "
                    f"{rev_progress:<8} Rp {t.reward_idr:<11,} {t.title}"
                )
            return 0

        if args.command == "inspect":
            task = store.get_task(args.task_id)
            if task is None:
                print(f"Error: Task '{args.task_id}' not found.", file=sys.stderr)
                return 1
            consensus = compute_consensus(task)
            print(f"[{task.task_id}] {task.title}")
            print(f"Category: {task.category.value} | Difficulty: {task.difficulty} | Reward: Rp {task.reward_idr:,}")
            print(f"Agent: {task.submission.agent_name} ({task.submission.model_id})")
            print(f"Automated Checks: {json.dumps(task.submission.automated_checks)}")
            print(f"Prompt: {task.submission.prompt}")
            print("\n--- Code Artifact ---")
            print(task.submission.code_artifact)
            if task.submission.ui_preview_notes:
                print(f"\nUI Preview Notes: {task.submission.ui_preview_notes}")
            print("\n--- Consensus ---")
            print(
                f"Status: {consensus.status.value} | Score: {consensus.consensus_score} | "
                f"Spread: {consensus.score_spread} | Agreement: {consensus.agreement_ratio}"
            )
            return 0

        if args.command == "submit-review":
            scores = _parse_dimension_scores(args.score, args.comment)
            review = EvaluationReview(
                review_id=f"REV-{args.task_id}-{args.trainer_id}",
                task_id=args.task_id,
                trainer_id=args.trainer_id,
                trainer_tier=TrainerTier(args.tier),
                scores=scores,
                verdict=ReviewVerdict(args.verdict),
                time_spent_seconds=args.time_spent,
                confidence=args.confidence,
                defect_tags=args.defect,
                summary_comment=args.comment,
            )
            updated = store.add_review(review)
            composite = compute_weighted_score(review.scores, updated.category)
            mismatches = detect_automated_vs_human_mismatch(updated.submission, review.scores)
            print(
                f"Review recorded for {updated.task_id} by {review.trainer_id}. "
                f"Weighted Score: {composite}/100 | Task Status: {updated.status.value}"
            )
            for flag in mismatches:
                print(f"  [HITL Flag] {flag}")
            return 0

        if args.command == "leaderboard":
            entries = build_leaderboard(store.list_tasks())
            if args.json:
                print(
                    json.dumps(
                        [
                            {
                                "agent_name": e.agent_name,
                                "model_id": e.model_id,
                                "evaluated_tasks": e.evaluated_tasks,
                                "avg_composite_score": e.avg_composite_score,
                                "avg_technical_accuracy": e.avg_technical_accuracy,
                                "avg_ui_quality": e.avg_ui_quality,
                                "approval_rate": e.approval_rate,
                                "common_defects": e.common_defects,
                            }
                            for e in entries
                        ],
                        indent=2,
                    )
                )
                return 0
            if not entries:
                print("No evaluated tasks yet.")
                return 0
            print(f"{'AGENT':<18} {'MODEL':<14} {'SCORE':<8} {'TECH':<7} {'UI':<7} {'APPROVAL':<10} DEFECTS")
            print("-" * 86)
            for e in entries:
                defects = ", ".join(e.common_defects) if e.common_defects else "-"
                print(
                    f"{e.agent_name:<18} {e.model_id:<14} {e.avg_composite_score:<8.1f} "
                    f"{e.avg_technical_accuracy:<7.2f} {e.avg_ui_quality:<7.2f} "
                    f"{e.approval_rate:<9.1f}% {defects}"
                )
            return 0

        if args.command == "trainer-stats":
            stats = compute_trainer_stats(args.trainer_id, store.list_tasks())
            print(
                f"Trainer: {stats.trainer_id}\n"
                f"Reviews Submitted: {stats.total_reviews}\n"
                f"Consensus Aligned: {stats.consensus_aligned_reviews}\n"
                f"Calibration Accuracy: {stats.calibration_accuracy}%\n"
                f"Avg Review Time: {stats.avg_review_seconds}s\n"
                f"Total Earned: Rp {stats.total_earned_idr:,}"
            )
            return 0

        if args.command == "serve":
            server = create_server(store, host=args.host, port=args.port)
            print(f"Serving AI Trainer Eval Portal API at http://{args.host}:{args.port}")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("\nShutting down server.")
                server.shutdown()
            return 0

        return 1
    finally:
        store.close()
