"""Rubric weighting, score normalization, and HITL review validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from .models import (
    ALLOWED_DEFECT_TAGS,
    AgentSubmission,
    EvaluationReview,
    RubricDimension,
    RubricScore,
    TaskCategory,
)

MIN_REALISTIC_REVIEW_SECONDS = 15

CATEGORY_WEIGHTS: Dict[TaskCategory, Dict[RubricDimension, float]] = {
    TaskCategory.CODE_GENERATION: {
        RubricDimension.TECHNICAL_ACCURACY: 0.40,
        RubricDimension.CODE_MAINTAINABILITY: 0.25,
        RubricDimension.UI_VISUAL_CRAFT: 0.05,
        RubricDimension.ACCESSIBILITY_UX: 0.05,
        RubricDimension.INSTRUCTION_FOLLOWING: 0.25,
    },
    TaskCategory.UI_IMPLEMENTATION: {
        RubricDimension.TECHNICAL_ACCURACY: 0.20,
        RubricDimension.CODE_MAINTAINABILITY: 0.15,
        RubricDimension.UI_VISUAL_CRAFT: 0.30,
        RubricDimension.ACCESSIBILITY_UX: 0.20,
        RubricDimension.INSTRUCTION_FOLLOWING: 0.15,
    },
    TaskCategory.BUG_FIX: {
        RubricDimension.TECHNICAL_ACCURACY: 0.45,
        RubricDimension.CODE_MAINTAINABILITY: 0.25,
        RubricDimension.UI_VISUAL_CRAFT: 0.05,
        RubricDimension.ACCESSIBILITY_UX: 0.05,
        RubricDimension.INSTRUCTION_FOLLOWING: 0.20,
    },
    TaskCategory.REFACTORING: {
        RubricDimension.TECHNICAL_ACCURACY: 0.30,
        RubricDimension.CODE_MAINTAINABILITY: 0.40,
        RubricDimension.UI_VISUAL_CRAFT: 0.05,
        RubricDimension.ACCESSIBILITY_UX: 0.05,
        RubricDimension.INSTRUCTION_FOLLOWING: 0.20,
    },
    TaskCategory.FULLSTACK_AGENT: {
        RubricDimension.TECHNICAL_ACCURACY: 0.30,
        RubricDimension.CODE_MAINTAINABILITY: 0.20,
        RubricDimension.UI_VISUAL_CRAFT: 0.20,
        RubricDimension.ACCESSIBILITY_UX: 0.15,
        RubricDimension.INSTRUCTION_FOLLOWING: 0.15,
    },
}


@dataclass(frozen=True)
class ValidationReport:
    """Result of validating an AI trainer's evaluation review."""

    is_valid: bool
    errors: List[str]
    warnings: List[str]


def get_weights_for_category(category: TaskCategory) -> Dict[RubricDimension, float]:
    """Return normalized rubric weights for the given task category."""
    return dict(CATEGORY_WEIGHTS[category])


def compute_weighted_score(
    scores: Dict[RubricDimension, RubricScore],
    category: TaskCategory,
) -> float:
    """Compute a 0-100 normalized score from 1-5 dimension ratings."""
    if not scores:
        raise ValueError("At least one rubric dimension score is required.")

    weights = CATEGORY_WEIGHTS[category]
    weighted_sum = 0.0
    total_weight = 0.0

    for dim, weight in weights.items():
        if dim in scores:
            rating = scores[dim].score
            if not 1 <= rating <= 5:
                raise ValueError(f"Score for {dim.value} must be between 1 and 5, got {rating}.")
            weighted_sum += rating * weight
            total_weight += weight

    if total_weight <= 0.0:
        raise ValueError("Provided scores do not match any weighted rubric dimension.")

    mean_1_to_5 = weighted_sum / total_weight
    normalized = ((mean_1_to_5 - 1.0) / 4.0) * 100.0
    return round(normalized, 2)


def detect_automated_vs_human_mismatch(
    submission: AgentSubmission,
    scores: Dict[RubricDimension, RubricScore],
) -> List[str]:
    """Identify discrepancies between automated CI signals and human review."""
    flags: List[str] = []
    tests_passed = submission.automated_checks.get("tests_passed")
    lint_clean = submission.automated_checks.get("lint_clean")

    tech = scores.get(RubricDimension.TECHNICAL_ACCURACY)
    maint = scores.get(RubricDimension.CODE_MAINTAINABILITY)
    a11y = scores.get(RubricDimension.ACCESSIBILITY_UX)

    if tests_passed is True and tech is not None and tech.score <= 2:
        flags.append(
            "Tests passed automatically, but human trainer rated technical accuracy <= 2 "
            "(possible weak test coverage or subtle logic bug)."
        )
    if tests_passed is False and tech is not None and tech.score >= 4:
        flags.append(
            "Automated tests failed, yet human trainer rated technical accuracy >= 4 "
            "(verify test fixture or environment mismatch)."
        )
    if lint_clean is True and maint is not None and maint.score <= 2:
        flags.append(
            "Linter passed, but human trainer flagged maintainability <= 2."
        )
    if submission.automated_checks.get("a11y_audit_passed") is True and a11y is not None and a11y.score <= 2:
        flags.append(
            "Automated a11y check passed, but human trainer identified accessibility UX defects."
        )
    return flags


def validate_review(review: EvaluationReview, require_all_dimensions: bool = True) -> ValidationReport:
    """Validate score ranges, defect tags, rationales, and anti-speeding heuristics."""
    errors: List[str] = []
    warnings: List[str] = []

    if not review.trainer_id.strip():
        errors.append("trainer_id must not be empty.")

    if not 0.0 <= review.confidence <= 1.0:
        errors.append("confidence must be between 0.0 and 1.0.")

    if review.time_spent_seconds < 0:
        errors.append("time_spent_seconds cannot be negative.")
    elif review.time_spent_seconds < MIN_REALISTIC_REVIEW_SECONDS:
        warnings.append(
            f"Review completed in {review.time_spent_seconds}s (< {MIN_REALISTIC_REVIEW_SECONDS}s); "
            "flagged for quality audit."
        )

    if require_all_dimensions:
        missing = [dim.value for dim in RubricDimension if dim not in review.scores]
        if missing:
            errors.append(f"Missing required rubric dimensions: {', '.join(missing)}.")

    for dim, rubric_score in review.scores.items():
        if not 1 <= rubric_score.score <= 5:
            errors.append(f"Score for {dim.value} must be between 1 and 5.")
        if rubric_score.score <= 2 and not rubric_score.rationale.strip():
            errors.append(
                f"Low score ({rubric_score.score}) on {dim.value} requires a written rationale."
            )

    unknown_tags = [tag for tag in review.defect_tags if tag not in ALLOWED_DEFECT_TAGS]
    if unknown_tags:
        errors.append(f"Unknown defect tags: {', '.join(unknown_tags)}.")

    return ValidationReport(
        is_valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )
