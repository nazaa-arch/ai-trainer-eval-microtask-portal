"use client";

import React, { useId, useState } from "react";
import {
  CATEGORY_WEIGHTS,
  DEFECT_TAGS,
  DIMENSION_LABELS,
  computeWeightedScore,
  detectAutomatedVsHumanMismatch,
  formatIdr,
  type DefectTag,
  type MicroTask,
  type ReviewVerdict,
  type RubricDimension,
  type RubricScore,
} from "@/lib/evaluation";
import { SAMPLE_TASKS } from "@/lib/sample-tasks";

const DIMENSIONS: RubricDimension[] = [
  "technical_accuracy",
  "code_maintainability",
  "ui_visual_craft",
  "accessibility_ux",
  "instruction_following",
];

type ScoreMap = Record<RubricDimension, 1 | 2 | 3 | 4 | 5>;

const DEFAULT_SCORES: ScoreMap = {
  technical_accuracy: 4,
  code_maintainability: 4,
  ui_visual_craft: 4,
  accessibility_ux: 3,
  instruction_following: 4,
};

export default function TrainerPortalPage() {
  const [tasks, setTasks] = useState<MicroTask[]>(SAMPLE_TASKS);
  const [selectedTaskId, setSelectedTaskId] = useState<string>(SAMPLE_TASKS[0].task_id);
  const [trainerId, setTrainerId] = useState<string>("trainer_andi_id");
  const [scores, setScores] = useState<ScoreMap>(DEFAULT_SCORES);
  const [verdict, setVerdict] = useState<ReviewVerdict>("approve");
  const [selectedDefects, setSelectedDefects] = useState<DefectTag[]>([]);
  const [comment, setComment] = useState<string>("");
  const [errorMessage, setErrorMessage] = useState<string>("");
  const [statusMessage, setStatusMessage] = useState<string>("");

  const formHeadingId = useId();
  const commentErrorId = useId();

  const selectedTask = tasks.find((t) => t.task_id === selectedTaskId) ?? tasks[0];

  const rubricScorePayload: Record<RubricDimension, RubricScore> = {
    technical_accuracy: {
      dimension: "technical_accuracy",
      score: scores.technical_accuracy,
      rationale: scores.technical_accuracy <= 2 ? comment : "",
    },
    code_maintainability: {
      dimension: "code_maintainability",
      score: scores.code_maintainability,
      rationale: scores.code_maintainability <= 2 ? comment : "",
    },
    ui_visual_craft: {
      dimension: "ui_visual_craft",
      score: scores.ui_visual_craft,
      rationale: scores.ui_visual_craft <= 2 ? comment : "",
    },
    accessibility_ux: {
      dimension: "accessibility_ux",
      score: scores.accessibility_ux,
      rationale: scores.accessibility_ux <= 2 ? comment : "",
    },
    instruction_following: {
      dimension: "instruction_following",
      score: scores.instruction_following,
      rationale: scores.instruction_following <= 2 ? comment : "",
    },
  };

  const liveScore = computeWeightedScore(rubricScorePayload, selectedTask.category);
  const mismatchFlags = detectAutomatedVsHumanMismatch(
    selectedTask.submission,
    rubricScorePayload
  );
  const hasLowScore = Object.values(scores).some((s) => s <= 2);

  function toggleDefect(tag: DefectTag) {
    setSelectedDefects((prev) =>
      prev.includes(tag) ? prev.filter((item) => item !== tag) : [...prev, tag]
    );
  }

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage("");
    setStatusMessage("");

    if (!trainerId.trim()) {
      setErrorMessage("Trainer ID is required before submitting a review.");
      return;
    }

    if (hasLowScore && !comment.trim()) {
      setErrorMessage(
        "Please provide written evaluation notes explaining any dimension rated 2 or lower."
      );
      return;
    }

    setTasks((prev) =>
      prev.map((task) => {
        if (task.task_id !== selectedTask.task_id) return task;
        const nextReviews = [
          ...task.reviews,
          {
            review_id: `REV-${task.task_id}-${Date.now()}`,
            task_id: task.task_id,
            trainer_id: trainerId.trim(),
            trainer_tier: "senior" as const,
            scores: rubricScorePayload,
            verdict,
            time_spent_seconds: 120,
            confidence: 0.9,
            defect_tags: selectedDefects,
            summary_comment: comment.trim(),
            created_at: new Date().toISOString(),
          },
        ];
        return {
          ...task,
          reviews: nextReviews,
          status:
            nextReviews.length >= task.required_reviews
              ? "consensus_reached"
              : "in_review",
        };
      })
    );

    setStatusMessage(
      `Submitted review for ${selectedTask.task_id} (${liveScore}/100). Reward queued: ${formatIdr(
        selectedTask.reward_idr
      )}.`
    );
    setComment("");
    setSelectedDefects([]);
  }

  return (
    <>
      <a href="#main-content" className="skip-link">
        Skip to evaluation workspace
      </a>

      <header className="portal-header">
        <div className="portal-header-inner">
          <div>
            <strong>AI Trainer &amp; Agent Eval Portal</strong>
            <div style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>
              Human-in-the-loop quality &amp; UI evaluation for coding agents
            </div>
          </div>
          <nav aria-label="Primary">
            <span className="badge">
              Queue: {tasks.filter((t) => t.status !== "consensus_reached").length} active
            </span>
          </nav>
        </div>
      </header>

      <main id="main-content" tabIndex={-1} className="portal-main">
        <aside aria-label="Evaluation queue">
          <section className="card">
            <h2 style={{ marginTop: 0 }}>Micro-Task Queue</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
              {tasks.map((task) => (
                <button
                  key={task.task_id}
                  type="button"
                  className="task-button"
                  aria-pressed={task.task_id === selectedTask.task_id}
                  onClick={() => {
                    setSelectedTaskId(task.task_id);
                    setErrorMessage("");
                    setStatusMessage("");
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      width: "100%",
                      gap: "0.5rem",
                    }}
                  >
                    <strong>{task.task_id}</strong>
                    <span className="badge">{formatIdr(task.reward_idr)}</span>
                  </div>
                  <span>{task.title}</span>
                  <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                    {task.category} · {task.status} ({task.reviews.length}/
                    {task.required_reviews} reviews)
                  </span>
                </button>
              ))}
            </div>
          </section>
        </aside>

        <section>
          <h1 style={{ marginTop: 0 }}>{selectedTask.title}</h1>

          <div className="card" style={{ marginBottom: "1.25rem" }}>
            <h2 style={{ marginTop: 0 }}>Agent Output &amp; Automated Checks</h2>
            <p>
              <strong>Agent:</strong> {selectedTask.submission.agent_name} (
              {selectedTask.submission.model_id})
            </p>
            <p>
              <strong>Prompt:</strong> {selectedTask.submission.prompt}
            </p>
            <pre className="code-block">
              <code>{selectedTask.submission.code_artifact}</code>
            </pre>
            {selectedTask.submission.ui_preview_notes && (
              <p>
                <strong>UI Preview Notes:</strong> {selectedTask.submission.ui_preview_notes}
              </p>
            )}
            <p style={{ marginBottom: 0 }}>
              <strong>Automated CI Signals:</strong>{" "}
              {Object.entries(selectedTask.submission.automated_checks)
                .map(([k, v]) => `${k}: ${v ? "PASS" : "FAIL"}`)
                .join(" | ")}
            </p>
          </div>

          <div className="card">
            <h2 id={formHeadingId} style={{ marginTop: 0 }}>
              Submit Human-in-the-Loop Evaluation
            </h2>

            <div role="status" aria-live="polite">
              {statusMessage && <div className="status-banner">{statusMessage}</div>}
            </div>

            {errorMessage && (
              <div role="alert" id={commentErrorId} className="mismatch-alert">
                {errorMessage}
              </div>
            )}

            <form aria-labelledby={formHeadingId} onSubmit={handleSubmit} noValidate>
              <div className="field-group">
                <label htmlFor="trainer-id">Trainer ID</label>
                <input
                  id="trainer-id"
                  name="trainer_id"
                  type="text"
                  className="field-input"
                  value={trainerId}
                  onChange={(e) => setTrainerId(e.target.value)}
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  required
                />
              </div>

              {DIMENSIONS.map((dim) => {
                const weightPct = Math.round(
                  CATEGORY_WEIGHTS[selectedTask.category][dim] * 100
                );
                return (
                  <fieldset key={dim} className="rating-fieldset">
                    <legend>
                      {DIMENSION_LABELS[dim]} ({weightPct}% weight)
                    </legend>
                    <div className="rating-options">
                      {([1, 2, 3, 4, 5] as const).map((val) => (
                        <label key={val} className="rating-option">
                          <input
                            type="radio"
                            name={`score-${dim}`}
                            value={val}
                            checked={scores[dim] === val}
                            onChange={() =>
                              setScores((prev) => ({ ...prev, [dim]: val }))
                            }
                          />
                          <span>{val}</span>
                        </label>
                      ))}
                    </div>
                  </fieldset>
                );
              })}

              <fieldset className="rating-fieldset">
                <legend>Defect Tags (optional)</legend>
                <div className="rating-options">
                  {DEFECT_TAGS.map((tag) => (
                    <label key={tag} className="rating-option">
                      <input
                        type="checkbox"
                        name="defect_tags"
                        value={tag}
                        checked={selectedDefects.includes(tag)}
                        onChange={() => toggleDefect(tag)}
                      />
                      <span>{tag}</span>
                    </label>
                  ))}
                </div>
              </fieldset>

              <div className="field-group">
                <label htmlFor="verdict-select">Overall Verdict</label>
                <select
                  id="verdict-select"
                  name="verdict"
                  className="field-select"
                  value={verdict}
                  onChange={(e) => setVerdict(e.target.value as ReviewVerdict)}
                >
                  <option value="approve">Approve</option>
                  <option value="needs_revision">Needs Revision</option>
                  <option value="reject">Reject</option>
                </select>
              </div>

              <div className="field-group">
                <label htmlFor="eval-comment">
                  Evaluation Rationale {hasLowScore ? "(Required for scores <= 2)" : "(Optional)"}
                </label>
                <textarea
                  id="eval-comment"
                  name="summary_comment"
                  className="field-textarea"
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  aria-invalid={Boolean(errorMessage && hasLowScore && !comment.trim())}
                  aria-describedby={errorMessage ? commentErrorId : undefined}
                />
              </div>

              {mismatchFlags.length > 0 && (
                <div className="mismatch-alert">
                  <strong>HITL Mismatch Signal:</strong>
                  <ul style={{ margin: "0.25rem 0 0", paddingLeft: "1.25rem" }}>
                    {mismatchFlags.map((flag) => (
                      <li key={flag}>{flag}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                  gap: "1rem",
                  marginTop: "1rem",
                }}
              >
                <div>
                  <strong>Weighted Composite Score:</strong> {liveScore} / 100
                </div>
                <button type="submit" className="primary-btn">
                  Submit Evaluation ({formatIdr(selectedTask.reward_idr)})
                </button>
              </div>
            </form>
          </div>
        </section>
      </main>
    </>
  );
}
