# AI Trainer & Agent Evaluation Micro-Task Portal

[![CI](https://github.com/nazaa-arch/ai-trainer-eval-microtask-portal/actions/workflows/ci.yml/badge.svg)](https://github.com/nazaa-arch/ai-trainer-eval-microtask-portal/actions/workflows/ci.yml) ![Update](https://img.shields.io/badge/label-update%20%7C%202026--12--19-2ea44f) ![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

A human-in-the-loop (HITL) micro-task portal for AI trainers and code reviewers evaluating **technical accuracy**, **code maintainability**, **UI visual craft**, **accessibility/UX**, and **instruction following** of coding agents.

Inspired by the growing demand for AI Trainer & Agent Evaluator workflows in Indonesia and globally, this starter repository pairs a **zero-dependency Python evaluation engine & REST API** with a **Next.js / TypeScript trainer workspace**.

---

## Key Features

- **Category-Weighted Rubric Engine**: Automatically adjusts scoring weights across `code_generation`, `ui_implementation`, `bug_fix`, `refactoring`, and `fullstack_agent` micro-tasks.
- **HITL Automated-vs-Human Mismatch Detection**: Flags submissions where CI checks (`tests_passed`, `lint_clean`, `a11y_audit_passed`) pass automatically yet human trainers uncover logic bugs or keyboard/accessibility failures.
- **Multi-Trainer Consensus & Escalation**: Aggregates ratings weighted by trainer tier (`junior`, `senior`, `lead_auditor`) and confidence, computing score spread, inter-rater agreement, and automatic escalation to `disputed` when reviewers diverge.
- **Agent Quality Leaderboard & Trainer Calibration**: Ranks evaluated coding agents by composite score, technical accuracy, UI craft, and recurring defect tags while tracking trainer calibration accuracy and micro-task payouts (IDR).
- **Zero-Dependency Python Backend + Next.js Frontend**: Runs completely on the Python 3.10+ standard library (`sqlite3`, `http.server`, `argparse`, `unittest`) with a matching TypeScript/Next.js starter UI.

---

## Architecture

```text
ai-trainer-eval-microtask-portal/
├── trainer_portal/             # Python standard-library package
│   ├── __init__.py             # Public exports
│   ├── __main__.py             # `python -m trainer_portal` entrypoint
│   ├── models.py               # Domain dataclasses & enums
│   ├── rubric.py               # Category weights, validation & HITL mismatch flags
│   ├── consensus.py            # Multi-trainer consensus, leaderboard & calibration
│   ├── store.py                # SQLite persistence & realistic demo task seeder
│   ├── server.py               # ThreadingHTTPServer REST API (/api/tasks, /api/leaderboard)
│   └── cli.py                  # CLI commands (seed, queue, inspect, submit-review, serve)
├── src/                        # Next.js + TypeScript starter UI
│   ├── lib/
│   │   ├── evaluation.ts       # Typed rubric & mismatch logic mirroring Python core
│   │   └── sample-tasks.ts     # Demo micro-task fixtures
│   └── app/
│       ├── layout.tsx
│       ├── globals.css
│       └── page.tsx            # Accessible micro-task evaluation workspace
├── tests/                      # Python unittest suite
│   ├── test_rubric.py
│   ├── test_consensus.py
│   └── test_store_and_cli.py
├── pyproject.toml
├── package.json
└── tsconfig.json
```

---

## Installation & Quick Start

### 1. Python Core & CLI (Zero Pip Installs Required)

Requires **Python 3.10+**.

```bash
# Seed realistic demo evaluation micro-tasks into portal.db
python -m trainer_portal seed

# View the evaluation queue
python -m trainer_portal queue

# Inspect a coding agent submission
python -m trainer_portal inspect MT-101

# Submit a human-in-the-loop review
python -m trainer_portal submit-review \
  --task-id MT-101 \
  --trainer-id trainer_naza_id \
  --tier senior \
  --score technical_accuracy=3 \
  --score code_maintainability=4 \
  --score ui_visual_craft=4 \
  --score accessibility_ux=2 \
  --score instruction_following=3 \
  --verdict needs_revision \
  --defect missing_a11y \
  --time-spent 140 \
  --comment "Missing Escape key handler and focus trap on modal drawer."

# View coding agent leaderboard
python -m trainer_portal leaderboard

# Check trainer calibration and IDR payout summary
python -m trainer_portal trainer-stats trainer_sari_id

# Start the local REST API server (http://127.0.0.1:8000)
python -m trainer_portal serve --port 8000
```

### 2. Next.js / TypeScript Portal UI (Optional)

```bash
npm install
npm run dev
```

`next.config.ts` proxies `/api/*` requests to `PORTAL_API_URL` (default `http://127.0.0.1:8000`) when running alongside `python -m trainer_portal serve`.

---

## REST API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/tasks` | List tasks (`?status=pending&category=ui_implementation`) |
| `GET` | `/api/tasks/{task_id}` | Task submission details and consensus breakdown |
| `POST` | `/api/tasks/{task_id}/reviews` | Submit a trainer review & return updated consensus/mismatch flags |
| `GET` | `/api/leaderboard` | Coding agent ranking by technical accuracy & UI quality |
| `GET` | `/api/trainers/{trainer_id}/stats` | Trainer calibration accuracy & IDR earnings |

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## License

MIT License — Copyright (c) 2026 Muhammad Naza Firmansyah. See [LICENSE](LICENSE).
