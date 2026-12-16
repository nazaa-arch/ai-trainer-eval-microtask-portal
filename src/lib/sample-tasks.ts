import type { MicroTask } from "./evaluation";

export const SAMPLE_TASKS: MicroTask[] = [
  {
    task_id: "MT-101",
    title: "Accessible Pricing Drawer with Keyboard Escape & Contrast",
    category: "ui_implementation",
    difficulty: "medium",
    reward_idr: 35000,
    required_reviews: 2,
    status: "in_review",
    created_at: "2026-12-16T08:00:00Z",
    submission: {
      agent_name: "CodeCraft-Agent",
      model_id: "coder-v2.5",
      prompt:
        "Build a responsive pricing drawer in React/TS with keyboard Escape support, focus trap, and WCAG AA contrast.",
      code_artifact: [
        "export function PricingDrawer({ open, onClose }: Props) {",
        "  return open ? (",
        "    <aside role='dialog' aria-modal='true' className='fixed right-0 top-0 w-96 bg-slate-900 text-slate-100 p-6'>",
        "      <button onClick={onClose} aria-label='Close drawer'>×</button>",
        "      <h2>Trainer Payout Tiers</h2>",
        "    </aside>",
        "  ) : null;",
        "}",
      ].join("\n"),
      ui_preview_notes:
        "Drawer slides in cleanly on desktop, but lacks Escape key listener and mobile width clamping.",
      automated_checks: {
        tests_passed: true,
        lint_clean: true,
        a11y_audit_passed: true,
      },
    },
    reviews: [
      {
        review_id: "REV-101-A",
        task_id: "MT-101",
        trainer_id: "trainer_sari_id",
        trainer_tier: "senior",
        scores: {
          technical_accuracy: {
            dimension: "technical_accuracy",
            score: 3,
            rationale: "Missing Escape handler despite prompt requirement.",
          },
          code_maintainability: { dimension: "code_maintainability", score: 4, rationale: "" },
          ui_visual_craft: { dimension: "ui_visual_craft", score: 4, rationale: "" },
          accessibility_ux: {
            dimension: "accessibility_ux",
            score: 2,
            rationale: "Has aria-modal='true' but no focus trap or Escape key close.",
          },
          instruction_following: { dimension: "instruction_following", score: 3, rationale: "" },
        },
        verdict: "needs_revision",
        time_spent_seconds: 145,
        confidence: 0.9,
        defect_tags: ["missing_a11y", "ignored_constraint"],
        summary_comment:
          "Automated a11y passed static lint, but keyboard UX fails Escape and focus trap.",
        created_at: "2026-12-16T08:15:00Z",
      },
    ],
  },
  {
    task_id: "MT-102",
    title: "Idempotent Webhook Signature Verification Fix",
    category: "bug_fix",
    difficulty: "hard",
    reward_idr: 50000,
    required_reviews: 2,
    status: "consensus_reached",
    created_at: "2026-12-16T08:30:00Z",
    submission: {
      agent_name: "FixBot-Pro",
      model_id: "reasoner-3",
      prompt:
        "Fix timing-attack vulnerability and replay bug in payment webhook HMAC verification.",
      code_artifact: [
        "import hmac, hashlib",
        "def verify_sig(secret: bytes, payload: bytes, sig: str) -> bool:",
        "    expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()",
        "    return hmac.compare_digest(expected, sig)",
      ].join("\n"),
      ui_preview_notes:
        "Backend-only diff; clean constant-time comparison, still needs timestamp tolerance check.",
      automated_checks: {
        tests_passed: true,
        lint_clean: true,
      },
    },
    reviews: [],
  },
  {
    task_id: "MT-103",
    title: "Fullstack Analytics Table with Sticky Header & CSV Export",
    category: "fullstack_agent",
    difficulty: "medium",
    reward_idr: 45000,
    required_reviews: 2,
    status: "pending",
    created_at: "2026-12-16T09:00:00Z",
    submission: {
      agent_name: "UI-Pilot",
      model_id: "omni-ui-1",
      prompt:
        "Create a Next.js analytics table with sticky column headers, responsive mobile card fallback, and CSV export.",
      code_artifact: [
        "export function MetricsTable({ rows }: { rows: Metric[] }) {",
        "  return (",
        "    <div className='overflow-x-auto'>",
        "      <table className='min-w-full divide-y divide-zinc-200'>...</table>",
        "    </div>",
        "  );",
        "}",
      ].join("\n"),
      ui_preview_notes:
        "Table looks crisp on 1440px, horizontal overflow slightly clips action column on 375px.",
      automated_checks: {
        tests_passed: true,
        lint_clean: true,
      },
    },
    reviews: [],
  },
];
