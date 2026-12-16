"""Multi-trainer consensus, inter-rater agreement, calibration, and leaderboard analytics."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from statistics import pstdev
from typing import Dict, List, Optional

from .models import (
    MicroTask,
    ReviewVerdict,
    RubricDimension,
    TaskCategory,
    TaskStatus,
    TrainerTier,
)
from .rubric import compute_weighted_score

MAX_CONSENSUS_SPREAD = 25.0  # Max 0-100 point spread (1.0 star on 1-5 scale) for automatic consensus


@dataclass(frozen=True)
class ConsensusResult:
    """Aggregated evaluation outcome across multiple AI trainers."""

    task_id: str
    status: TaskStatus
    consensus_score: Optional[float]
    score_spread: float
    agreement_ratio: float
    majority_verdict: Optional[ReviewVerdict]
    dimension_averages: Dict[str, float]
    top_defect_tags: List[str]
    needs_lead_auditor: bool


@dataclass(frozen=True)
class AgentLeaderboardEntry:
    """Aggregated quality metrics for a coding agent across evaluated tasks."""

    agent_name: str
    model_id: str
    evaluated_tasks: int
    avg_composite_score: float
    avg_technical_accuracy: float
    avg_ui_quality: float
    approval_rate: float
    common_defects: List[str]


@dataclass(frozen=True)
class TrainerStats:
    """Calibration and micro-task reward summary for an AI trainer."""

    trainer_id: str
    total_reviews: int
    consensus_aligned_reviews: int
    calibration_accuracy: float
    avg_review_seconds: float
    total_earned_idr: int


def compute_consensus(task: MicroTask) -> ConsensusResult:
    """Compute weighted consensus score, agreement ratio, and target task status."""
    reviews = task.reviews
    if not reviews:
        return ConsensusResult(
            task_id=task.task_id,
            status=TaskStatus.PENDING,
            consensus_score=None,
            score_spread=0.0,
            agreement_ratio=0.0,
            majority_verdict=None,
            dimension_averages={},
            top_defect_tags=[],
            needs_lead_auditor=False,
        )

    review_scores = [compute_weighted_score(r.scores, task.category) for r in reviews]
    weighted_numerator = 0.0
    weighted_denominator = 0.0
    for review, score in zip(reviews, review_scores):
        effective_weight = review.trainer_tier.weight * max(0.25, review.confidence)
        weighted_numerator += score * effective_weight
        weighted_denominator += effective_weight

    consensus_score = round(weighted_numerator / weighted_denominator, 2)
    spread = round(max(review_scores) - min(review_scores), 2)

    verdict_counts = Counter(r.verdict for r in reviews)
    top_verdict, top_count = verdict_counts.most_common(1)[0]
    agreement_ratio = round(top_count / len(reviews), 2)

    dim_totals: Dict[RubricDimension, List[int]] = {dim: [] for dim in RubricDimension}
    tag_counter: Counter[str] = Counter()
    for review in reviews:
        for dim, sc in review.scores.items():
            dim_totals[dim].append(sc.score)
        tag_counter.update(review.defect_tags)

    dimension_averages = {
        dim.value: round(sum(vals) / len(vals), 2)
        for dim, vals in dim_totals.items()
        if vals
    }
    top_defect_tags = [tag for tag, _ in tag_counter.most_common(3)]

    if len(reviews) < task.required_reviews:
        status = TaskStatus.IN_REVIEW
        needs_lead_auditor = False
        majority_verdict = None
    else:
        has_lead_auditor = any(r.trainer_tier == TrainerTier.LEAD_AUDITOR for r in reviews)
        strict_majority = top_count > (len(reviews) / 2.0)
        low_spread = spread <= MAX_CONSENSUS_SPREAD

        if strict_majority and (low_spread or has_lead_auditor):
            status = TaskStatus.CONSENSUS_REACHED
            needs_lead_auditor = False
            majority_verdict = top_verdict
        else:
            status = TaskStatus.DISPUTED
            needs_lead_auditor = True
            majority_verdict = top_verdict if strict_majority else None

    return ConsensusResult(
        task_id=task.task_id,
        status=status,
        consensus_score=consensus_score,
        score_spread=spread,
        agreement_ratio=agreement_ratio,
        majority_verdict=majority_verdict,
        dimension_averages=dimension_averages,
        top_defect_tags=top_defect_tags,
        needs_lead_auditor=needs_lead_auditor,
    )


def compute_inter_rater_stddev(task: MicroTask) -> float:
    """Return population standard deviation of composite review scores (0-100)."""
    if len(task.reviews) < 2:
        return 0.0
    scores = [compute_weighted_score(r.scores, task.category) for r in task.reviews]
    return round(pstdev(scores), 2)


def build_leaderboard(tasks: List[MicroTask]) -> List[AgentLeaderboardEntry]:
    """Rank coding agents across tasks that have at least one review."""
    grouped: Dict[tuple[str, str], List[MicroTask]] = {}
    for task in tasks:
        if not task.reviews:
            continue
        key = (task.submission.agent_name, task.submission.model_id)
        grouped.setdefault(key, []).append(task)

    entries: List[AgentLeaderboardEntry] = []
    for (agent_name, model_id), agent_tasks in grouped.items():
        composite_scores: List[float] = []
        tech_scores: List[float] = []
        ui_scores: List[float] = []
        approvals = 0
        defects: Counter[str] = Counter()

        for task in agent_tasks:
            result = compute_consensus(task)
            if result.consensus_score is not None:
                composite_scores.append(result.consensus_score)
            if RubricDimension.TECHNICAL_ACCURACY.value in result.dimension_averages:
                tech_scores.append(result.dimension_averages[RubricDimension.TECHNICAL_ACCURACY.value])

            ui_vals = [
                result.dimension_averages[d]
                for d in (
                    RubricDimension.UI_VISUAL_CRAFT.value,
                    RubricDimension.ACCESSIBILITY_UX.value,
                )
                if d in result.dimension_averages
            ]
            if ui_vals:
                ui_scores.append(sum(ui_vals) / len(ui_vals))

            if result.majority_verdict == ReviewVerdict.APPROVE:
                approvals += 1
            elif result.majority_verdict is None and task.reviews:
                if task.reviews[0].verdict == ReviewVerdict.APPROVE:
                    approvals += 1

            for review in task.reviews:
                defects.update(review.defect_tags)

        n = len(agent_tasks)
        entries.append(
            AgentLeaderboardEntry(
                agent_name=agent_name,
                model_id=model_id,
                evaluated_tasks=n,
                avg_composite_score=round(sum(composite_scores) / len(composite_scores), 2)
                if composite_scores
                else 0.0,
                avg_technical_accuracy=round(sum(tech_scores) / len(tech_scores), 2)
                if tech_scores
                else 0.0,
                avg_ui_quality=round(sum(ui_scores) / len(ui_scores), 2) if ui_scores else 0.0,
                approval_rate=round((approvals / n) * 100.0, 1),
                common_defects=[tag for tag, _ in defects.most_common(3)],
            )
        )

    entries.sort(key=lambda e: (-e.avg_composite_score, -e.approval_rate, e.agent_name))
    return entries


def compute_trainer_stats(trainer_id: str, tasks: List[MicroTask]) -> TrainerStats:
    """Compute calibration accuracy and earned micro-task payout for a trainer."""
    total_reviews = 0
    aligned = 0
    evaluable = 0
    total_seconds = 0
    total_idr = 0

    for task in tasks:
        consensus = compute_consensus(task)
        for review in task.reviews:
            if review.trainer_id != trainer_id:
                continue
            total_reviews += 1
            total_seconds += review.time_spent_seconds

            # Trainer earns task reward once their review is submitted and passes basic audit
            if review.time_spent_seconds >= 15:
                total_idr += task.reward_idr

            if consensus.consensus_score is not None and len(task.reviews) >= 2:
                evaluable += 1
                review_score = compute_weighted_score(review.scores, task.category)
                if abs(review_score - consensus.consensus_score) <= MAX_CONSENSUS_SPREAD:
                    aligned += 1

    calibration = round((aligned / evaluable) * 100.0, 1) if evaluable > 0 else 100.0
    avg_seconds = round(total_seconds / total_reviews, 1) if total_reviews > 0 else 0.0

    return TrainerStats(
        trainer_id=trainer_id,
        total_reviews=total_reviews,
        consensus_aligned_reviews=aligned,
        calibration_accuracy=calibration,
        avg_review_seconds=avg_seconds,
        total_earned_idr=total_idr,
    )
