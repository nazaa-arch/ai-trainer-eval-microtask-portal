"""Zero-dependency HTTP REST API server for the AI Trainer Evaluation Portal."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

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
from .rubric import detect_automated_vs_human_mismatch
from .store import PortalStore


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, indent=2).encode("utf-8")


def make_handler(store: PortalStore) -> type[BaseHTTPRequestHandler]:
    """Create an HTTP request handler bound to a PortalStore instance."""

    class PortalRequestHandler(BaseHTTPRequestHandler):
        server_version = "AITrainerPortal/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            return  # Keep server output clean during tests and CLI runs

        def _send_json(self, status: HTTPStatus, payload: Any) -> None:
            body = _json_bytes(payload)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                raise ValueError("Request body is required.")
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object.")
            return data

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)

            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "service": "ai-trainer-eval-portal"})
                return

            if path == "/api/tasks":
                try:
                    status_filter = (
                        TaskStatus(qs["status"][0]) if "status" in qs and qs["status"] else None
                    )
                    cat_filter = (
                        TaskCategory(qs["category"][0])
                        if "category" in qs and qs["category"]
                        else None
                    )
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return

                tasks = store.list_tasks(status=status_filter, category=cat_filter)
                items = []
                for task in tasks:
                    consensus = compute_consensus(task)
                    d = task.to_dict()
                    d["consensus"] = {
                        "consensus_score": consensus.consensus_score,
                        "score_spread": consensus.score_spread,
                        "agreement_ratio": consensus.agreement_ratio,
                        "majority_verdict": consensus.majority_verdict.value
                        if consensus.majority_verdict
                        else None,
                        "needs_lead_auditor": consensus.needs_lead_auditor,
                    }
                    items.append(d)
                self._send_json(HTTPStatus.OK, {"tasks": items, "count": len(items)})
                return

            if path.startswith("/api/tasks/"):
                task_id = path.split("/api/tasks/", 1)[1]
                if "/" in task_id or not task_id:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})
                    return
                task = store.get_task(task_id)
                if task is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Task '{task_id}' not found."})
                    return
                consensus = compute_consensus(task)
                payload = task.to_dict()
                payload["consensus"] = {
                    "consensus_score": consensus.consensus_score,
                    "score_spread": consensus.score_spread,
                    "agreement_ratio": consensus.agreement_ratio,
                    "majority_verdict": consensus.majority_verdict.value
                    if consensus.majority_verdict
                    else None,
                    "dimension_averages": consensus.dimension_averages,
                    "top_defect_tags": consensus.top_defect_tags,
                    "needs_lead_auditor": consensus.needs_lead_auditor,
                }
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/leaderboard":
                tasks = store.list_tasks()
                entries = build_leaderboard(tasks)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "leaderboard": [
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
                        ]
                    },
                )
                return

            if path.startswith("/api/trainers/") and path.endswith("/stats"):
                trainer_id = path[len("/api/trainers/") : -len("/stats")].strip("/")
                if not trainer_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing trainer_id."})
                    return
                stats = compute_trainer_stats(trainer_id, store.list_tasks())
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "trainer_id": stats.trainer_id,
                        "total_reviews": stats.total_reviews,
                        "consensus_aligned_reviews": stats.consensus_aligned_reviews,
                        "calibration_accuracy": stats.calibration_accuracy,
                        "avg_review_seconds": stats.avg_review_seconds,
                        "total_earned_idr": stats.total_earned_idr,
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/")

            if path.startswith("/api/tasks/") and path.endswith("/reviews"):
                task_id = path[len("/api/tasks/") : -len("/reviews")].strip("/")
                if not task_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing task_id."})
                    return

                try:
                    data = self._read_json_body()
                    scores_raw = data.get("scores", {})
                    if not isinstance(scores_raw, dict):
                        raise ValueError("'scores' must be an object mapping rubric dimensions.")

                    scores = {}
                    for dim_key, val in scores_raw.items():
                        dim = RubricDimension(dim_key)
                        if isinstance(val, dict):
                            scores[dim] = RubricScore(
                                dimension=dim,
                                score=int(val["score"]),
                                rationale=str(val.get("rationale", "")),
                            )
                        else:
                            scores[dim] = RubricScore(dimension=dim, score=int(val))

                    review = EvaluationReview(
                        review_id=str(data.get("review_id") or f"REV-{task_id}-{data['trainer_id']}"),
                        task_id=task_id,
                        trainer_id=str(data["trainer_id"]),
                        trainer_tier=TrainerTier(data.get("trainer_tier", TrainerTier.JUNIOR.value)),
                        scores=scores,
                        verdict=ReviewVerdict(data["verdict"]),
                        time_spent_seconds=int(data.get("time_spent_seconds", 60)),
                        confidence=float(data.get("confidence", 0.85)),
                        defect_tags=[str(t) for t in data.get("defect_tags", [])],
                        summary_comment=str(data.get("summary_comment", "")),
                    )
                    updated_task = store.add_review(review)
                except KeyError as exc:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
                    return
                except (ValueError, TypeError, json.JSONDecodeError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return

                mismatch_flags = detect_automated_vs_human_mismatch(
                    updated_task.submission, review.scores
                )
                consensus = compute_consensus(updated_task)
                self._send_json(
                    HTTPStatus.CREATED,
                    {
                        "task": updated_task.to_dict(),
                        "mismatch_flags": mismatch_flags,
                        "consensus": {
                            "status": consensus.status.value,
                            "consensus_score": consensus.consensus_score,
                            "score_spread": consensus.score_spread,
                            "needs_lead_auditor": consensus.needs_lead_auditor,
                        },
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    return PortalRequestHandler


def create_server(
    store: PortalStore, host: str = "127.0.0.1", port: int = 8000
) -> ThreadingHTTPServer:
    """Instantiate a ThreadingHTTPServer bound to the given PortalStore."""
    handler_cls = make_handler(store)
    return ThreadingHTTPServer((host, port), handler_cls)
