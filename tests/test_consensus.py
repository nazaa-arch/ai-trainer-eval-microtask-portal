"""Unit tests for multi-trainer consensus, calibration, and agent leaderboard."""

import unittest

from trainer_portal.consensus import (
    build_leaderboard,
    compute_consensus,
    compute_inter_rater_stddev,
    compute_trainer_stats,
)
from trainer_portal.models import (
    AgentSubmission,
    EvaluationReview,
    MicroTask,
    ReviewVerdict,
    RubricDimension,
    RubricScore,
    TaskCategory,
    TaskStatus,
    TrainerTier,
)


def make_review(
    review_id: str,
    task_id: str,
    trainer_id: str,
    tier: TrainerTier,
    rating: int,
    verdict: ReviewVerdict,
    time_spent: int = 120,
    tags: list[str] | None = None,
) -> EvaluationReview:
    scores = {
        dim: RubricScore(
            dimension=dim,
            score=rating,
            rationale="Defect found" if rating <= 2 else "",
        )
        for dim in RubricDimension
    }
    return EvaluationReview(
        review_id=review_id,
        task_id=task_id,
        trainer_id=trainer_id,
        trainer_tier=tier,
        scores=scores,
        verdict=verdict,
        time_spent_seconds=time_spent,
        confidence=0.9,
        defect_tags=tags or [],
    )


def make_task(task_id: str, agent_name: str = "AgentA") -> MicroTask:
    return MicroTask(
        task_id=task_id,
        title=f"Task {task_id}",
        category=TaskCategory.FULLSTACK_AGENT,
        difficulty="medium",
        reward_idr=40000,
        required_reviews=2,
        submission=AgentSubmission(
            agent_name=agent_name,
            model_id="v1",
            prompt="Implement component",
            code_artifact="export const X = () => null;",
            automated_checks={"tests_passed": True},
        ),
    )


class ConsensusTests(unittest.TestCase):
    def test_pending_and_in_review_transitions(self) -> None:
        task = make_task("MT-1")
        pending = compute_consensus(task)
        self.assertEqual(pending.status, TaskStatus.PENDING)
        self.assertIsNone(pending.consensus_score)

        task.reviews.append(
            make_review("R1", "MT-1", "t1", TrainerTier.JUNIOR, 4, ReviewVerdict.APPROVE)
        )
        in_review = compute_consensus(task)
        self.assertEqual(in_review.status, TaskStatus.IN_REVIEW)
        self.assertEqual(in_review.consensus_score, 75.0)

    def test_consensus_reached_with_aligned_reviews(self) -> None:
        task = make_task("MT-2")
        task.reviews = [
            make_review("R1", "MT-2", "t1", TrainerTier.JUNIOR, 4, ReviewVerdict.APPROVE),
            make_review("R2", "MT-2", "t2", TrainerTier.SENIOR, 5, ReviewVerdict.APPROVE),
        ]
        result = compute_consensus(task)
        self.assertEqual(result.status, TaskStatus.CONSENSUS_REACHED)
        self.assertEqual(result.majority_verdict, ReviewVerdict.APPROVE)
        self.assertFalse(result.needs_lead_auditor)
        # Senior review (100) weighted 1.25 vs Junior (75) weighted 1.0 -> > 87.5
        self.assertGreater(result.consensus_score or 0.0, 87.5)

    def test_disputed_when_spread_exceeds_threshold(self) -> None:
        task = make_task("MT-3")
        task.reviews = [
            make_review("R1", "MT-3", "t1", TrainerTier.JUNIOR, 2, ReviewVerdict.REJECT, tags=["broken_edge_case"]),
            make_review("R2", "MT-3", "t2", TrainerTier.SENIOR, 5, ReviewVerdict.APPROVE),
        ]
        result = compute_consensus(task)
        self.assertEqual(result.status, TaskStatus.DISPUTED)
        self.assertTrue(result.needs_lead_auditor)
        self.assertGreater(compute_inter_rater_stddev(task), 0.0)

    def test_lead_auditor_resolves_dispute(self) -> None:
        task = make_task("MT-4")
        task.reviews = [
            make_review("R1", "MT-4", "t1", TrainerTier.JUNIOR, 2, ReviewVerdict.REJECT),
            make_review("R2", "MT-4", "t2", TrainerTier.SENIOR, 4, ReviewVerdict.APPROVE),
            make_review("R3", "MT-4", "t3", TrainerTier.LEAD_AUDITOR, 4, ReviewVerdict.APPROVE),
        ]
        result = compute_consensus(task)
        self.assertEqual(result.status, TaskStatus.CONSENSUS_REACHED)
        self.assertEqual(result.majority_verdict, ReviewVerdict.APPROVE)
        self.assertFalse(result.needs_lead_auditor)

    def test_leaderboard_and_trainer_stats(self) -> None:
        task_a = make_task("MT-A", agent_name="AlphaAgent")
        task_a.reviews = [
            make_review("R1", "MT-A", "trainer_x", TrainerTier.SENIOR, 5, ReviewVerdict.APPROVE),
            make_review("R2", "MT-A", "trainer_y", TrainerTier.JUNIOR, 4, ReviewVerdict.APPROVE),
        ]

        task_b = make_task("MT-B", agent_name="BetaAgent")
        task_b.reviews = [
            make_review("R3", "MT-B", "trainer_x", TrainerTier.SENIOR, 2, ReviewVerdict.REJECT, tags=["layout_overflow"]),
            make_review("R4", "MT-B", "trainer_y", TrainerTier.JUNIOR, 2, ReviewVerdict.REJECT, tags=["layout_overflow"]),
        ]

        board = build_leaderboard([task_a, task_b])
        self.assertEqual(len(board), 2)
        self.assertEqual(board[0].agent_name, "AlphaAgent")
        self.assertEqual(board[0].approval_rate, 100.0)
        self.assertEqual(board[1].common_defects, ["layout_overflow"])

        stats = compute_trainer_stats("trainer_x", [task_a, task_b])
        self.assertEqual(stats.total_reviews, 2)
        self.assertEqual(stats.calibration_accuracy, 100.0)
        self.assertEqual(stats.total_earned_idr, 80000)


if __name__ == "__main__":
    unittest.main()
