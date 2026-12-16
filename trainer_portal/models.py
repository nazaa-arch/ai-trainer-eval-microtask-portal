"""Core domain models for the AI Trainer & Agent Evaluation Micro-Task Portal."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional


class TaskCategory(str, Enum):
    CODE_GENERATION = "code_generation"
    UI_IMPLEMENTATION = "ui_implementation"
    BUG_FIX = "bug_fix"
    REFACTORING = "refactoring"
    FULLSTACK_AGENT = "fullstack_agent"


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_REVIEW = "in_review"
    CONSENSUS_REACHED = "consensus_reached"
    DISPUTED = "disputed"
    ARCHIVED = "archived"


class TrainerTier(str, Enum):
    JUNIOR = "junior"
    SENIOR = "senior"
    LEAD_AUDITOR = "lead_auditor"

    @property
    def weight(self) -> float:
        weights = {
            TrainerTier.JUNIOR: 1.0,
            TrainerTier.SENIOR: 1.25,
            TrainerTier.LEAD_AUDITOR: 1.5,
        }
        return weights[self]


class RubricDimension(str, Enum):
    TECHNICAL_ACCURACY = "technical_accuracy"
    CODE_MAINTAINABILITY = "code_maintainability"
    UI_VISUAL_CRAFT = "ui_visual_craft"
    ACCESSIBILITY_UX = "accessibility_ux"
    INSTRUCTION_FOLLOWING = "instruction_following"


class ReviewVerdict(str, Enum):
    APPROVE = "approve"
    NEEDS_REVISION = "needs_revision"
    REJECT = "reject"


ALLOWED_DEFECT_TAGS = frozenset({
    "hallucinated_api",
    "broken_edge_case",
    "security_risk",
    "type_error",
    "layout_overflow",
    "poor_contrast",
    "missing_a11y",
    "unresponsive_ui",
    "ignored_constraint",
    "redundant_code",
})


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class RubricScore:
    """Single dimension evaluation score (1-5) with rationale."""

    dimension: RubricDimension
    score: int
    rationale: str = ""

    def to_dict(self) -> dict:
        return {
            "dimension": self.dimension.value,
            "score": self.score,
            "rationale": self.rationale,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RubricScore":
        return cls(
            dimension=RubricDimension(data["dimension"]),
            score=int(data["score"]),
            rationale=str(data.get("rationale", "")),
        )


@dataclass
class AgentSubmission:
    """Output produced by a coding agent for a given prompt."""

    agent_name: str
    model_id: str
    prompt: str
    code_artifact: str
    ui_preview_notes: str = ""
    automated_checks: Dict[str, bool] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "agent_name": self.agent_name,
            "model_id": self.model_id,
            "prompt": self.prompt,
            "code_artifact": self.code_artifact,
            "ui_preview_notes": self.ui_preview_notes,
            "automated_checks": dict(self.automated_checks),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AgentSubmission":
        return cls(
            agent_name=str(data["agent_name"]),
            model_id=str(data["model_id"]),
            prompt=str(data["prompt"]),
            code_artifact=str(data["code_artifact"]),
            ui_preview_notes=str(data.get("ui_preview_notes", "")),
            automated_checks={
                str(k): bool(v) for k, v in data.get("automated_checks", {}).items()
            },
        )


@dataclass
class EvaluationReview:
    """A single human-in-the-loop micro-task review submitted by an AI trainer."""

    review_id: str
    task_id: str
    trainer_id: str
    trainer_tier: TrainerTier
    scores: Dict[RubricDimension, RubricScore]
    verdict: ReviewVerdict
    time_spent_seconds: int
    confidence: float = 0.85
    defect_tags: List[str] = field(default_factory=list)
    summary_comment: str = ""
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict:
        return {
            "review_id": self.review_id,
            "task_id": self.task_id,
            "trainer_id": self.trainer_id,
            "trainer_tier": self.trainer_tier.value,
            "scores": {dim.value: sc.to_dict() for dim, sc in self.scores.items()},
            "verdict": self.verdict.value,
            "time_spent_seconds": self.time_spent_seconds,
            "confidence": self.confidence,
            "defect_tags": list(self.defect_tags),
            "summary_comment": self.summary_comment,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EvaluationReview":
        raw_scores = data.get("scores", {})
        parsed_scores: Dict[RubricDimension, RubricScore] = {}
        for key, val in raw_scores.items():
            dim = RubricDimension(key)
            if isinstance(val, dict):
                parsed_scores[dim] = RubricScore.from_dict(val)
            else:
                parsed_scores[dim] = RubricScore(dimension=dim, score=int(val))

        return cls(
            review_id=str(data["review_id"]),
            task_id=str(data["task_id"]),
            trainer_id=str(data["trainer_id"]),
            trainer_tier=TrainerTier(data.get("trainer_tier", TrainerTier.JUNIOR.value)),
            scores=parsed_scores,
            verdict=ReviewVerdict(data["verdict"]),
            time_spent_seconds=int(data["time_spent_seconds"]),
            confidence=float(data.get("confidence", 0.85)),
            defect_tags=[str(t) for t in data.get("defect_tags", [])],
            summary_comment=str(data.get("summary_comment", "")),
            created_at=str(data.get("created_at", utc_now_iso())),
        )


@dataclass
class MicroTask:
    """An evaluation micro-task queued for AI trainers."""

    task_id: str
    title: str
    category: TaskCategory
    difficulty: str
    reward_idr: int
    submission: AgentSubmission
    required_reviews: int = 2
    status: TaskStatus = TaskStatus.PENDING
    reviews: List[EvaluationReview] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "title": self.title,
            "category": self.category.value,
            "difficulty": self.difficulty,
            "reward_idr": self.reward_idr,
            "required_reviews": self.required_reviews,
            "status": self.status.value,
            "submission": self.submission.to_dict(),
            "reviews": [r.to_dict() for r in self.reviews],
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MicroTask":
        return cls(
            task_id=str(data["task_id"]),
            title=str(data["title"]),
            category=TaskCategory(data["category"]),
            difficulty=str(data.get("difficulty", "medium")),
            reward_idr=int(data.get("reward_idr", 25000)),
            required_reviews=int(data.get("required_reviews", 2)),
            status=TaskStatus(data.get("status", TaskStatus.PENDING.value)),
            submission=AgentSubmission.from_dict(data["submission"]),
            reviews=[EvaluationReview.from_dict(r) for r in data.get("reviews", [])],
            created_at=str(data.get("created_at", utc_now_iso())),
        )
