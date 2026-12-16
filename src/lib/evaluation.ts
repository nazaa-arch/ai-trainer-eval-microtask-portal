export type TaskCategory =
  | "code_generation"
  | "ui_implementation"
  | "bug_fix"
  | "refactoring"
  | "fullstack_agent";

export type TaskStatus =
  | "pending"
  | "in_review"
  | "consensus_reached"
  | "disputed"
  | "archived";

export type TrainerTier = "junior" | "senior" | "lead_auditor";

export type RubricDimension =
  | "technical_accuracy"
  | "code_maintainability"
  | "ui_visual_craft"
  | "accessibility_ux"
  | "instruction_following";

export type ReviewVerdict = "approve" | "needs_revision" | "reject";

export const DEFECT_TAGS = [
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
] as const;

export type DefectTag = (typeof DEFECT_TAGS)[number];

export interface RubricScore {
  dimension: RubricDimension;
  score: 1 | 2 | 3 | 4 | 5;
  rationale: string;
}

export interface AgentSubmission {
  agent_name: string;
  model_id: string;
  prompt: string;
  code_artifact: string;
  ui_preview_notes: string;
  automated_checks: Record<string, boolean>;
}

export interface EvaluationReview {
  review_id: string;
  task_id: string;
  trainer_id: string;
  trainer_tier: TrainerTier;
  scores: Record<RubricDimension, RubricScore>;
  verdict: ReviewVerdict;
  time_spent_seconds: number;
  confidence: number;
  defect_tags: DefectTag[];
  summary_comment: string;
  created_at: string;
}

export interface MicroTask {
  task_id: string;
  title: string;
  category: TaskCategory;
  difficulty: "easy" | "medium" | "hard";
  reward_idr: number;
  required_reviews: number;
  status: TaskStatus;
  submission: AgentSubmission;
  reviews: EvaluationReview[];
  created_at: string;
}

export const CATEGORY_WEIGHTS: Record<TaskCategory, Record<RubricDimension, number>> = {
  code_generation: {
    technical_accuracy: 0.4,
    code_maintainability: 0.25,
    ui_visual_craft: 0.05,
    accessibility_ux: 0.05,
    instruction_following: 0.25,
  },
  ui_implementation: {
    technical_accuracy: 0.2,
    code_maintainability: 0.15,
    ui_visual_craft: 0.3,
    accessibility_ux: 0.2,
    instruction_following: 0.15,
  },
  bug_fix: {
    technical_accuracy: 0.45,
    code_maintainability: 0.25,
    ui_visual_craft: 0.05,
    accessibility_ux: 0.05,
    instruction_following: 0.2,
  },
  refactoring: {
    technical_accuracy: 0.3,
    code_maintainability: 0.4,
    ui_visual_craft: 0.05,
    accessibility_ux: 0.05,
    instruction_following: 0.2,
  },
  fullstack_agent: {
    technical_accuracy: 0.3,
    code_maintainability: 0.2,
    ui_visual_craft: 0.2,
    accessibility_ux: 0.15,
    instruction_following: 0.15,
  },
};

export const TIER_WEIGHTS: Record<TrainerTier, number> = {
  junior: 1.0,
  senior: 1.25,
  lead_auditor: 1.5,
};

export const DIMENSION_LABELS: Record<RubricDimension, string> = {
  technical_accuracy: "Technical Accuracy",
  code_maintainability: "Code Maintainability",
  ui_visual_craft: "UI Visual Craft",
  accessibility_ux: "Accessibility & UX",
  instruction_following: "Instruction Following",
};

export function computeWeightedScore(
  scores: Partial<Record<RubricDimension, RubricScore>>,
  category: TaskCategory
): number {
  const weights = CATEGORY_WEIGHTS[category];
  let weightedSum = 0;
  let totalWeight = 0;

  for (const [dim, weight] of Object.entries(weights) as [RubricDimension, number][]) {
    const entry = scores[dim];
    if (entry) {
      weightedSum += entry.score * weight;
      totalWeight += weight;
    }
  }

  if (totalWeight <= 0) {
    return 0;
  }

  const mean1To5 = weightedSum / totalWeight;
  return Math.round(((mean1To5 - 1) / 4) * 10000) / 100;
}

export function detectAutomatedVsHumanMismatch(
  submission: AgentSubmission,
  scores: Partial<Record<RubricDimension, RubricScore>>
): string[] {
  const flags: string[] = [];
  const tech = scores.technical_accuracy?.score;
  const a11y = scores.accessibility_ux?.score;

  if (submission.automated_checks.tests_passed === true && tech !== undefined && tech <= 2) {
    flags.push("Automated tests passed, but human trainer scored Technical Accuracy <= 2.");
  }
  if (submission.automated_checks.a11y_audit_passed === true && a11y !== undefined && a11y <= 2) {
    flags.push("Automated a11y audit passed, but human trainer identified accessibility UX defects.");
  }
  return flags;
}

export function formatIdr(amount: number): string {
  return new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(amount);
}
