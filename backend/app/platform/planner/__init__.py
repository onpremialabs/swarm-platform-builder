"""Planificador de agentes (SPEC-043). Catálogo cerrado, validación y propuesta del plan."""
from app.platform.planner.catalog import AgentEntry, Catalog, build_catalog
from app.platform.planner.rag_readiness import RagReadiness, check_rag_readiness
from app.platform.planner.propose import PlanProposal, PlanProposalError, PlanStep, propose_plan
from app.platform.planner.config import PlannerConfig, PlannerConfigError, parse_planner
from app.platform.planner.context_agent import (
    ContextAgentUnavailable, ContextValidation, TurnOutcome, validate_context,
)
from app.platform.planner.recommend import (
    AgentRecommendation, InstalledModel, ProfileRule, pairs_from_loops, recommend_models,
)
from app.platform.planner.validate import PlanIssue, PlanValidation, validate_plan

__all__ = [
    "PlannerConfig", "PlannerConfigError", "parse_planner",
    "ContextAgentUnavailable", "ContextValidation", "TurnOutcome", "validate_context",
    "RagReadiness", "check_rag_readiness",
    "AgentEntry", "Catalog", "build_catalog",
    "PlanProposal", "PlanProposalError", "PlanStep", "propose_plan",
    "AgentRecommendation", "InstalledModel", "ProfileRule", "pairs_from_loops", "recommend_models",
    "PlanIssue", "PlanValidation", "validate_plan",
]
