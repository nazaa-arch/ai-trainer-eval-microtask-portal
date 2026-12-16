"""Unit tests for rubric scoring, validation, and HITL mismatch detection."""

import unittest

from trainer_portal.models import (
    AgentSubmission,
    EvaluationReview,
    ReviewVerdict,
    RubricDimension,
    RubricScore,
    TaskCategory,
    TrainerTier,
)
from trainer_portal.rubric import (
    compute_weighted_score,
    detect_automated_vs_human_mismatch,
    get_weights_for_category,
    validate_review,
)


def make_scores(values: dict[RubricDimension, int], rationale: str = "") -> dict[RubricDimension, RubricScore]:
    return {
        dim: RubricScore(dimension=dim, score=val, rationale=rationale if val <= 2 else "")
        for dim, val in values.items()
    }


class RubricTests(unittest.TestCase):
    def test_category_weights_sum_to_one(self) -> None:
        for category in TaskCategory:
            weights = get_weights_for_category(category)
            self.assertAlmostEqual(sum(weights.values()), 1.0, places=5)

    def test_weighted_score_extremes(self) -> None:
        all_five = make_scores({d: 5 for d in RubricDimension})
        all_one = make_scores({d: 1 for d in RubricDimension}, rationale="Failed completely")
        self.assertEqual(compute_weighted_score(all_five, TaskCategory.UI_IMPLEMENTATION), 100.0)
        self.assertEqual(compute_weighted_score(all_one, TaskCategory.BUG_FIX), 0.0)

    def test_ui_vs_bugfix_weighting_difference(self) -> None:
        # High UI craft & a11y, low technical accuracy
        scores = make_scores(
            {
                RubricDimension.TECHNICAL_ACCURACY: 2,
                RubricDimension.CODE_MAINTAINABILITY: 3,
                RubricDimension.UI_VISUAL_CRAFT: 5,
                RubricDimension.ACCESSIBILITY_UX: 5,
                RubricDimension.INSTRUCTION_FOLLOWING: 3,
            },
            rationale="Logic bug in state update",
        )
        ui_score = compute_weighted_score(scores, TaskCategory.UI_IMPLEMENTATION)
        bug_score = compute_weighted_score(scores, TaskCategory.BUG_FIX)
        self.assertGreater(ui_score, bug_score)

    def test_compute_weighted_score_rejects_out_of_range(self) -> None:
        scores = {RubricDimension.TECHNICAL_ACCURACY: RubricScore(RubricDimension.TECHNICAL_ACCURACY, 6)}
        with self.assertRaises(ValueError):
            compute_weighted_score(scores, TaskCategory.CODE_GENERATION)

    def test_validate_review_requires_rationale_for_low_scores(self) -> None:
        scores = {
            dim: RubricScore(dimension=dim, score=2 if dim == RubricDimension.TECHNICAL_ACCURACY else 4)
            for dim in RubricDimension
        }
        review = EvaluationReview(
            review_id="R1",
            task_id="MT-1",
            trainer_id="trainer_1",
            trainer_tier=TrainerTier.JUNIOR,
            scores=scores,
            verdict=ReviewVerdict.NEEDS_REVISION,
            time_spent_seconds=90,
        )
        report = validate_review(review)
        self.assertFalse(report.is_valid)
        self.assertTrue(any("rationale" in err for err in report.errors))

    def test_validate_review_flags_speeding_and_unknown_tag(self) -> None:
        scores = make_scores({d: 4 for d in RubricDimension})
        review = EvaluationReview(
            review_id="R2",
            task_id="MT-1",
            trainer_id="trainer_2",
            trainer_tier=TrainerTier.SENIOR,
            scores=scores,
            verdict=ReviewVerdict.APPROVE,
            time_spent_seconds=5,
            defect_tags=["made_up_tag"],
        )
        report = validate_review(review)
        self.assertFalse(report.is_valid)
        self.assertTrue(any("Unknown defect tags" in err for err in report.errors))
        self.assertTrue(any("quality audit" in warn for warn in report.warnings))

    def test_detect_automated_vs_human_mismatch(self) -> None:
        submission = AgentSubmission(
            agent_name="AgentX",
            model_id="m1",
            prompt="Build button",
            code_artifact="<button>Go</button>",
            automated_checks={"tests_passed": True, "a11y_audit_passed": True},
        )
        scores = make_scores(
            {
                RubricDimension.TECHNICAL_ACCURACY: 2,
                RubricDimension.CODE_MAINTAINABILITY: 4,
                RubricDimension.UI_VISUAL_CRAFT: 4,
                RubricDimension.ACCESSIBILITY_UX: 1,
                RubricDimension.INSTRUCTION_FOLLOWING: 3,
            },
            rationale="Broken handler and missing contrast",
        )
        flags = detect_automated_vs_human_mismatch(submission, scores)
        self.assertEqual(len(flags), 2)


if __name__ == "__main__":
    unittest.main()
