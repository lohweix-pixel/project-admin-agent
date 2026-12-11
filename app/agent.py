"""Multi-agent ADK architecture with strategic model routing, memory, and guardrails."""

from __future__ import annotations

from google.adk.agents import Agent, SequentialAgent
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps import App, EventsCompactionConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.models import Gemini
from google.adk.tools import FunctionTool
from google.adk.tools.preload_memory_tool import PreloadMemoryTool

from app.config import load_config
from app.memory import after_agent_memory_callback
from app.observability import configure_logging, configure_tracing
from app.plugins import SafetyAndPolicyPlugin
from app.prompts import (
    COORDINATOR_INSTRUCTION,
    RISK_ANALYST_INSTRUCTION,
    STAKEHOLDER_COMMS_INSTRUCTION,
    TRANSCRIPT_DISTILLER_INSTRUCTION,
)
from app.tools import (
    distill_meeting_transcript,
    escalate_critical_blocker,
    list_overdue_deliverables,
    needs_blocker_confirmation,
    publish_stakeholder_digest,
    register_action_item,
)

config = load_config()
configure_logging(config.log_level)
if config.enable_telemetry:
    configure_tracing(config.otel_service_name, config.otel_endpoint)

# Human-in-the-loop (HITL) protected tools.
escalate_blocker_tool = FunctionTool(
    escalate_critical_blocker,
    require_confirmation=needs_blocker_confirmation,
)
publish_digest_tool = FunctionTool(
    publish_stakeholder_digest,
    require_confirmation=True,
)

# Specialized sub-agents using strategic model routing:
# - FAST_MODEL (gemini-2.5-flash) for extraction, lookup, and drafting.
# - REASONING_MODEL (gemini-2.5-pro) for dependency/risk analysis & planning.
transcript_distiller_agent = Agent(
    name="transcript_distiller",
    model=config.fast_model,
    description="Distills meeting transcripts into redacted notes and registers action items.",
    instruction=TRANSCRIPT_DISTILLER_INSTRUCTION,
    tools=[distill_meeting_transcript, register_action_item],
)

risk_blocker_analyst_agent = Agent(
    name="risk_blocker_analyst",
    model=config.reasoning_model,
    description="Analyzes overdue deliverables and release-gate blockers; escalates high risks.",
    instruction=RISK_ANALYST_INSTRUCTION,
    tools=[list_overdue_deliverables, escalate_blocker_tool],
)

stakeholder_comms_agent = Agent(
    name="stakeholder_comms",
    model=config.fast_model,
    description="Drafts executive status digests and publishes them after human confirmation.",
    instruction=STAKEHOLDER_COMMS_INSTRUCTION,
    tools=[list_overdue_deliverables, publish_digest_tool],
)

# Sequential pipeline demonstrating deterministic multi-step digest generation.
delivery_digest_pipeline = SequentialAgent(
    name="delivery_digest_pipeline",
    description="Runs risk analysis followed by executive stakeholder digest drafting.",
    sub_agents=[risk_blocker_analyst_agent, stakeholder_comms_agent],
)

# Root coordinator orchestrating sub-agents, preloaded long-term memory, and async writes.
root_agent = Agent(
    name="project_atlas_coordinator",
    model=config.fast_model,
    description="Coordinates Project Atlas deliverables, transcripts, blockers, and digests.",
    instruction=COORDINATOR_INSTRUCTION,
    sub_agents=[
        transcript_distiller_agent,
        risk_blocker_analyst_agent,
        stakeholder_comms_agent,
        delivery_digest_pipeline,
    ],
    tools=[PreloadMemoryTool()],
    after_agent_callback=after_agent_memory_callback,
)

# App name must match the directory name ("app") for ADK evaluation compatibility.
app = App(
    name="app",
    root_agent=root_agent,
    plugins=[SafetyAndPolicyPlugin(app_env=config.app_env)],
    context_cache_config=ContextCacheConfig(
        min_tokens=2048,
        ttl_seconds=1800,
        cache_intervals=10,
    ),
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=config.compaction_interval,
        overlap_size=config.compaction_overlap,
        summarizer=LlmEventSummarizer(llm=Gemini(model=config.fast_model)),
    ),
)
