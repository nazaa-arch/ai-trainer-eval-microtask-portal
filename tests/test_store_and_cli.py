"""Integration tests for SQLite store, CLI commands, and HTTP REST API server."""

import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path

from trainer_portal.cli import main as cli_main
from trainer_portal.models import (
    EvaluationReview,
    ReviewVerdict,
    RubricDimension,
    RubricScore,
    TaskCategory,
    TaskStatus,
    TrainerTier,
)
from trainer_portal.server import create_server
from trainer_portal.store import PortalStore, seed_demo_store


class StoreCliAndServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = PortalStore(":memory:")
        seed_demo_store(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_seed_and_filter_tasks(self) -> None:
        all_tasks = self.store.list_tasks()
        self.assertEqual(len(all_tasks), 3)
        pending = self.store.list_tasks(status=TaskStatus.PENDING)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].task_id, "MT-103")
        ui_tasks = self.store.list_tasks(category=TaskCategory.UI_IMPLEMENTATION)
        self.assertEqual(len(ui_tasks), 1)

    def test_add_review_updates_task_status_to_consensus(self) -> None:
        review = EvaluationReview(
            review_id="REV-101-B",
            task_id="MT-101",
            trainer_id="trainer_eka_id",
            trainer_tier=TrainerTier.SENIOR,
            scores={
                RubricDimension.TECHNICAL_ACCURACY: RubricScore(RubricDimension.TECHNICAL_ACCURACY, 3),
                RubricDimension.CODE_MAINTAINABILITY: RubricScore(RubricDimension.CODE_MAINTAINABILITY, 4),
                RubricDimension.UI_VISUAL_CRAFT: RubricScore(RubricDimension.UI_VISUAL_CRAFT, 4),
                RubricDimension.ACCESSIBILITY_UX: RubricScore(
                    RubricDimension.ACCESSIBILITY_UX, 2, "Focus trap missing."
                ),
                RubricDimension.INSTRUCTION_FOLLOWING: RubricScore(RubricDimension.INSTRUCTION_FOLLOWING, 3),
            },
            verdict=ReviewVerdict.NEEDS_REVISION,
            time_spent_seconds=135,
            confidence=0.88,
            defect_tags=["missing_a11y"],
            summary_comment="Confirmed missing keyboard Escape & focus trap.",
        )
        updated = self.store.add_review(review)
        self.assertEqual(updated.status, TaskStatus.CONSENSUS_REACHED)
        self.assertEqual(len(updated.reviews), 2)

    def test_cli_workflow_with_temp_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "test_portal.db")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["--db", db_path, "seed"])
            self.assertEqual(rc, 0)
            self.assertIn("Seeded 3 micro-tasks", buf.getvalue())

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["--db", db_path, "queue", "--json"])
            self.assertEqual(rc, 0)
            queued = json.loads(buf.getvalue())
            self.assertEqual(len(queued), 3)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(
                    [
                        "--db",
                        db_path,
                        "submit-review",
                        "--task-id",
                        "MT-103",
                        "--trainer-id",
                        "trainer_cli",
                        "--tier",
                        "senior",
                        "--score",
                        "technical_accuracy=4",
                        "--score",
                        "code_maintainability=4",
                        "--score",
                        "ui_visual_craft=3",
                        "--score",
                        "accessibility_ux=3",
                        "--score",
                        "instruction_following=4",
                        "--verdict",
                        "approve",
                        "--time-spent",
                        "110",
                        "--comment",
                        "Solid layout; minor mobile overflow.",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertIn("Task Status: in_review", buf.getvalue())

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli_main(["--db", db_path, "leaderboard", "--json"])
            self.assertEqual(rc, 0)
            lb = json.loads(buf.getvalue())
            self.assertGreaterEqual(len(lb), 2)

    def test_http_api_endpoints(self) -> None:
        server = create_server(self.store, host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health") as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read().decode())["status"], "ok")

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/tasks") as resp:
                data = json.loads(resp.read().decode())
                self.assertEqual(data["count"], 3)

            payload = json.dumps(
                {
                    "trainer_id": "trainer_api_1",
                    "trainer_tier": "senior",
                    "verdict": "needs_revision",
                    "time_spent_seconds": 150,
                    "confidence": 0.9,
                    "defect_tags": ["unresponsive_ui"],
                    "summary_comment": "Action column clipped on mobile 375px.",
                    "scores": {
                        "technical_accuracy": {"score": 4, "rationale": ""},
                        "code_maintainability": {"score": 4, "rationale": ""},
                        "ui_visual_craft": {"score": 2, "rationale": "Clipped column on mobile"},
                        "accessibility_ux": {"score": 3, "rationale": ""},
                        "instruction_following": {"score": 3, "rationale": ""},
                    },
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/tasks/MT-103/reviews",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 201)
                created = json.loads(resp.read().decode())
                self.assertEqual(created["consensus"]["status"], "in_review")

            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/trainers/trainer_api_1/stats") as resp:
                stats = json.loads(resp.read().decode())
                self.assertEqual(stats["total_reviews"], 1)
                self.assertEqual(stats["total_earned_idr"], 45000)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
