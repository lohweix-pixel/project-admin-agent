A strictly synthetic, public-safe multi-agent Project Admin & Delivery Coordinator built with the Google Agent Development Kit (ADK). It models Project Atlas at fictional Acme Cloud — tracking deliverables, distilling meeting transcripts, escalating blockers, and drafting executive status digests.

Synthetic Data Notice: Every organization, project, deliverable, person, email (@example.com), and transcript in this repository is fictional. No production data, customer information, or credentials are included.
Architecture
User
  │
  ▼
project_atlas_coordinator  (gemini-2.5-flash)
  ├── PreloadMemoryTool + async after_agent_memory_callback
  ├── SafetyAndPolicyPlugin (prompt-injection block, PII redaction, intent/outcome logs, env policy)
  ├── ContextCacheConfig + EventsCompactionConfig (sliding-window summarization)
  │
  ├── transcript_distiller     (gemini-2.5-flash)
  │     ├── distill_meeting_transcript
  │     └── register_action_item
  ├── risk_blocker_analyst     (gemini-2.5-pro)
  │     ├── list_overdue_deliverables
  │     └── escalate_critical_blocker  [HITL confirmation for high/critical]
  ├── stakeholder_comms        (gemini-2.5-flash)
  │     ├── list_overdue_deliverables
  │     └── publish_stakeholder_digest [HITL confirmation always required]
  └── delivery_digest_pipeline (SequentialAgent: analyst -> comms)
  AgentOps Rubric Coverage
Pillar	Implementation
Tool & Interface Design	Google-style docstrings, descriptive tool names (app/tools.py), strict Pydantic v2 JSON schemas (app/schemas.py), and guided ToolResult recovery hints.
Context & Memory	Constitution system prompts (app/prompts.py), EventsCompactionConfig + ContextCacheConfig (app/agent.py), SQLite / Vertex AI SessionService (app/runtime.py), and async non-blocking memory consolidation (app/memory.py).
Orchestration & Logic	Coordinator + sub-agents + SequentialAgent (app/agent.py), Flash/Pro model routing (app/config.py), SafetyAndPolicyPlugin (app/plugins.py), and ADK FunctionTool(..., require_confirmation=...) HITL stops.
Observability & Tracing	Single-line redacted JSON logs (app/observability.py), explicit tool_intent + tool_outcome audit events, OpenTelemetry spans, and active PII/secret redaction (app/privacy.py).
Infrastructure & CI/CD	Golden evaluation set (tests/eval/), unit tests (tests/unit/), Terraform IaC (infra/terraform/), GitHub Actions CI (.github/workflows/ci.yml), and Secret Manager / env-only secrets (app/secrets.py).
Quick Start (Local)
bash
# 1. Create environment and install dependencies
uv sync --extra dev
# 2. Configure environment (never commit .env)
cp .env.example .env
# 3. Run unit tests, linting, and type checks
uv run ruff check app tests
uv run mypy app
uv run pytest tests/unit
# 4. Run locally with ADK CLI / Web Playground
adk web .
Using agents-cli & Terraform (Optional Cloud Deployment)
bash
# Install agents-cli and ADK skills
uvx google-agents-cli setup
# Enhance with deployment wrappers if deploying to Agent Runtime
agents-cli scaffold enhance --deployment-target agent_runtime --yes
# Provision supporting GCP resources (least-privilege SA, Artifact Registry, Secret Manager, Pub/Sub)
cd infra/terraform
terraform init
terraform plan -var="project_id=<YOUR_PROJECT_ID>"
Evaluation

Run the golden regression evaluation set against a configured Gemini / Vertex AI environment:

bash
adk eval app tests/eval/evalsets/project_admin.evalset.json \
  --config_file_path=tests/eval/eval_config.json
Repository Structure
text
app/
  agent.py          # Multi-agent hierarchy, HITL tools, compaction, caching, plugin registration
  config.py         # Environment-based configuration & Flash/Pro routing
  memory.py         # Non-blocking async memory consolidation
  observability.py  # Structured JSON formatter & OpenTelemetry spans
  plugins.py        # SafetyAndPolicyPlugin (guardrails + intent/outcome logs)
  privacy.py        # Regex-based PII & secret redaction
  prompts.py        # Constitution-style system instructions
  runtime.py        # SQLite / Vertex AI / InMemory Session & Memory factories
  schemas.py        # Pydantic v2 input/output JSON schemas
  secrets.py        # Environment / Secret Manager lookup
  store.py          # Persistent SQLite store seeded with synthetic Project Atlas data
  tools.py          # Project Admin tools with guided error recovery
  data/seed_project_atlas.json
infra/terraform/    # Least-privilege IAM, Secret Manager, Artifact Registry, Pub/Sub
tests/eval/         # Golden evalset & judge config
tests/unit/         # Unit tests for privacy, logging, store, safety, and plugins
