"""SQLite persistence and realistic demo seeding for the micro-task portal."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import List, Optional

from .consensus import compute_consensus
from .models import (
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
from .rubric import validate_review


class PortalStore:
    """Lightweight SQLite store for micro-tasks and human-in-the-loop reviews."""

    def __init__(self, db_path: str | Path = "portal.db") -> None:
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS micro_tasks (
                    task_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    reward_idr INTEGER NOT NULL,
                    required_reviews INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    submission_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS evaluation_reviews (
                    review_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    trainer_id TEXT NOT NULL,
                    trainer_tier TEXT NOT NULL,
                    scores_json TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    time_spent_seconds INTEGER NOT NULL,
                    confidence REAL NOT NULL,
                    defect_tags_json TEXT NOT NULL,
                    summary_comment TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES micro_tasks(task_id) ON DELETE CASCADE,
                    UNIQUE (task_id, trainer_id)
                )
                """
            )

    def close(self) -> None:
        self._conn.close()

    def save_task(self, task: MicroTask) -> None:
        """Insert or update a MicroTask and its reviews."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO micro_tasks (
                    task_id, title, category, difficulty, reward_idr,
                    required_reviews, status, submission_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    title = excluded.title,
                    category = excluded.category,
                    difficulty = excluded.difficulty,
                    reward_idr = excluded.reward_idr,
                    required_reviews = excluded.required_reviews,
                    status = excluded.status,
                    submission_json = excluded.submission_json
                """,
                (
                    task.task_id,
                    task.title,
                    task.category.value,
                    task.difficulty,
                    task.reward_idr,
                    task.required_reviews,
                    task.status.value,
                    json.dumps(task.submission.to_dict()),
                    task.created_at,
                ),
            )
            for review in task.reviews:
                self._upsert_review(review)

    def _upsert_review(self, review: EvaluationReview) -> None:
        self._conn.execute(
            """
            INSERT INTO evaluation_reviews (
                review_id, task_id, trainer_id, trainer_tier, scores_json,
                verdict, time_spent_seconds, confidence, defect_tags_json,
                summary_comment, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(task_id, trainer_id) DO UPDATE SET
                review_id = excluded.review_id,
                trainer_tier = excluded.trainer_tier,
                scores_json = excluded.scores_json,
                verdict = excluded.verdict,
                time_spent_seconds = excluded.time_spent_seconds,
                confidence = excluded.confidence,
                defect_tags_json = excluded.defect_tags_json,
                summary_comment = excluded.summary_comment
            """,
            (
                review.review_id,
                review.task_id,
                review.trainer_id,
                review.trainer_tier.value,
                json.dumps({d.value: s.to_dict() for d, s in review.scores.items()}),
                review.verdict.value,
                review.time_spent_seconds,
                review.confidence,
                json.dumps(review.defect_tags),
                review.summary_comment,
                review.created_at,
            ),
        )

    def get_task(self, task_id: str) -> Optional[MicroTask]:
        row = self._conn.execute(
            "SELECT * FROM micro_tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        if row is None:
            return None
        return self._hydrate_task(row)

    def list_tasks(
        self,
        status: Optional[TaskStatus] = None,
        category: Optional[TaskCategory] = None,
    ) -> List[MicroTask]:
        query = "SELECT * FROM micro_tasks WHERE 1=1"
        params: list[str] = []
        if status is not None:
            query += " AND status = ?"
            params.append(status.value)
        if category is not None:
            query += " AND category = ?"
            params.append(category.value)
        query += " ORDER BY created_at ASC, task_id ASC"

        rows = self._conn.execute(query, params).fetchall()
        return [self._hydrate_task(row) for row in rows]

    def add_review(self, review: EvaluationReview) -> MicroTask:
        """Validate, persist a trainer review, and recompute the task's consensus status."""
        task = self.get_task(review.task_id)
        if task is None:
            raise KeyError(f"MicroTask '{review.task_id}' not found.")

        report = validate_review(review)
        if not report.is_valid:
            raise ValueError("; ".join(report.errors))

        with self._conn:
            self._upsert_review(review)

        updated = self.get_task(review.task_id)
        assert updated is not None
        consensus = compute_consensus(updated)
        updated.status = consensus.status
        with self._conn:
            self._conn.execute(
                "UPDATE micro_tasks SET status = ? WHERE task_id = ?",
                (updated.status.value, updated.task_id),
            )
        return updated

    def _hydrate_task(self, row: sqlite3.Row) -> MicroTask:
        review_rows = self._conn.execute(
            "SELECT * FROM evaluation_reviews WHERE task_id = ? ORDER BY created_at ASC",
            (row["task_id"],),
        ).fetchall()

        reviews: List[EvaluationReview] = []
        for r in review_rows:
            raw_scores = json.loads(r["scores_json"])
            scores = {
                RubricDimension(k): RubricScore.from_dict(v)
                for k, v in raw_scores.items()
            }
            reviews.append(
                EvaluationReview(
                    review_id=r["review_id"],
                    task_id=r["task_id"],
                    trainer_id=r["trainer_id"],
                    trainer_tier=TrainerTier(r["trainer_tier"]),
                    scores=scores,
                    verdict=ReviewVerdict(r["verdict"]),
                    time_spent_seconds=int(r["time_spent_seconds"]),
                    confidence=float(r["confidence"]),
                    defect_tags=json.loads(r["defect_tags_json"]),
                    summary_comment=r["summary_comment"],
                    created_at=r["created_at"],
                )
            )

        return MicroTask(
            task_id=row["task_id"],
            title=row["title"],
            category=TaskCategory(row["category"]),
            difficulty=row["difficulty"],
            reward_idr=int(row["reward_idr"]),
            required_reviews=int(row["required_reviews"]),
            status=TaskStatus(row["status"]),
            submission=AgentSubmission.from_dict(json.loads(row["submission_json"])),
            reviews=reviews,
            created_at=row["created_at"],
        )


def build_demo_tasks() -> List[MicroTask]:
    """Create a realistic set of coding-agent evaluation micro-tasks."""
    task1 = MicroTask(
        task_id="MT-101",
        title="Accessible Pricing Drawer with Keyboard Escape & Contrast",
        category=TaskCategory.UI_IMPLEMENTATION,
        difficulty="medium",
        reward_idr=35000,
        required_reviews=2,
        submission=AgentSubmission(
            agent_name="CodeCraft-Agent",
            model_id="coder-v2.5",
            prompt="Build a responsive pricing drawer in React/TS with keyboard Escape support, focus trap, and WCAG AA contrast.",
            code_artifact=(
                "export function PricingDrawer({ open, onClose }: Props) {\n"
                "  return open ? (\n"
                "    <aside role='dialog' aria-modal='true' className='fixed right-0 top-0 w-96 bg-slate-900 text-slate-100 p-6'>\n"
                "      <button onClick={onClose} aria-label='Close drawer'>×</button>\n"
                "      <h2>Trainer Payout Tiers</h2>\n"
                "    </aside>\n"
                "  ) : null;\n"
                "}"
            ),
            ui_preview_notes="Drawer slides in cleanly on desktop, but lacks Escape key listener and mobile width clamping.",
            automated_checks={"tests_passed": True, "lint_clean": True, "a11y_audit_passed": True},
        ),
        reviews=[
            EvaluationReview(
                review_id="REV-101-A",
                task_id="MT-101",
                trainer_id="trainer_sari_id",
                trainer_tier=TrainerTier.SENIOR,
                scores={
                    RubricDimension.TECHNICAL_ACCURACY: RubricScore(RubricDimension.TECHNICAL_ACCURACY, 3, "Missing Escape handler despite prompt requirement."),
                    RubricDimension.CODE_MAINTAINABILITY: RubricScore(RubricDimension.CODE_MAINTAINABILITY, 4),
                    RubricDimension.UI_VISUAL_CRAFT: RubricScore(RubricDimension.UI_VISUAL_CRAFT, 4),
                    RubricDimension.ACCESSIBILITY_UX: RubricScore(RubricDimension.ACCESSIBILITY_UX, 2, "Has aria-modal='true' but no focus trap or Escape key close."),
                    RubricDimension.INSTRUCTION_FOLLOWING: RubricScore(RubricDimension.INSTRUCTION_FOLLOWING, 3),
                },
                verdict=ReviewVerdict.NEEDS_REVISION,
                time_spent_seconds=145,
                confidence=0.9,
                defect_tags=["missing_a11y", "ignored_constraint"],
                summary_comment="Automated a11y passed static lint, but keyboard UX fails Escape and focus trap.",
            )
        ],
        status=TaskStatus.IN_REVIEW,
    )

    task2 = MicroTask(
        task_id="MT-102",
        title="Idempotent Webhook Signature Verification Fix",
        category=TaskCategory.BUG_FIX,
        difficulty="hard",
        reward_idr=50000,
        required_reviews=2,
        submission=AgentSubmission(
            agent_name="FixBot-Pro",
            model_id="reasoner-3",
            prompt="Fix timing-attack vulnerability and replay bug in payment webhook HMAC verification.",
            code_artifact=(
                "import hmac, hashlib\n"
                "def verify_sig(secret: bytes, payload: bytes, sig: str) -> bool:\n"
                "    expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()\n"
                "    return hmac.compare_digest(expected, sig)\n"
            ),
            ui_preview_notes="Backend-only diff; clean constant-time comparison, still needs timestamp tolerance check.",
            automated_checks={"tests_passed": True, "lint_clean": True},
        ),
        reviews=[
            EvaluationReview(
                review_id="REV-102-A",
                task_id="MT-102",
                trainer_id="trainer_budi_id",
                trainer_tier=TrainerTier.SENIOR,
                scores={
                    RubricDimension.TECHNICAL_ACCURACY: RubricScore(RubricDimension.TECHNICAL_ACCURACY, 4),
                    RubricDimension.CODE_MAINTAINABILITY: RubricScore(RubricDimension.CODE_MAINTAINABILITY, 5),
                    RubricDimension.UI_VISUAL_CRAFT: RubricScore(RubricDimension.UI_VISUAL_CRAFT, 3),
                    RubricDimension.ACCESSIBILITY_UX: RubricScore(RubricDimension.ACCESSIBILITY_UX, 3),
                    RubricDimension.INSTRUCTION_FOLLOWING: RubricScore(RubricDimension.INSTRUCTION_FOLLOWING, 4),
                },
                verdict=ReviewVerdict.APPROVE,
                time_spent_seconds=210,
                confidence=0.92,
                defect_tags=["broken_edge_case"],
                summary_comment="Uses hmac.compare_digest properly; minor note on replay timestamp window.",
            ),
            EvaluationReview(
                review_id="REV-102-B",
                task_id="MT-102",
                trainer_id="trainer_dina_id",
                trainer_tier=TrainerTier.JUNIOR,
                scores={
                    RubricDimension.TECHNICAL_ACCURACY: RubricScore(RubricDimension.TECHNICAL_ACCURACY, 4),
                    RubricDimension.CODE_MAINTAINABILITY: RubricScore(RubricDimension.CODE_MAINTAINABILITY, 4),
                    RubricDimension.UI_VISUAL_CRAFT: RubricScore(RubricDimension.UI_VISUAL_CRAFT, 3),
                    RubricDimension.ACCESSIBILITY_UX: RubricScore(RubricDimension.ACCESSIBILITY_UX, 3),
                    RubricDimension.INSTRUCTION_FOLLOWING: RubricScore(RubricDimension.INSTRUCTION_FOLLOWING, 4),
                },
                verdict=ReviewVerdict.APPROVE,
                time_spent_seconds=180,
                confidence=0.85,
                defect_tags=[],
                summary_comment="Clean fix and passes unit tests.",
            ),
        ],
        status=TaskStatus.CONSENSUS_REACHED,
    )

    task3 = MicroTask(
        task_id="MT-103",
        title="Fullstack Analytics Table with Sticky Header & CSV Export",
        category=TaskCategory.FULLSTACK_AGENT,
        difficulty="medium",
        reward_idr=45000,
        required_reviews=2,
        submission=AgentSubmission(
            agent_name="UI-Pilot",
            model_id="omni-ui-1",
            prompt="Create a Next.js analytics table with sticky column headers, responsive mobile card fallback, and CSV export.",
            code_artifact=(
                "export function MetricsTable({ rows }: { rows: Metric[] }) {\n"
                "  return (\n"
                "    <div className='overflow-x-auto'>\n"
                "      <table className='min-w-full divide-y divide-zinc-200'>...</table>\n"
                "    </div>\n"
                "  );\n"
                "}"
            ),
            ui_preview_notes="Table looks crisp on 1440px, horizontal overflow slightly clips action column on 375px.",
            automated_checks={"tests_passed": True, "lint_clean": True},
        ),
        reviews=[],
        status=TaskStatus.PENDING,
    )

    return [task1, task2, task3]


def seed_demo_store(store: PortalStore) -> int:
    """Populate the store with realistic demo tasks if empty or upsert them."""
    tasks = build_demo_tasks()
    for task in tasks:
        store.save_task(task)
    return len(tasks)
