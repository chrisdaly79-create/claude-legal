"""Structured data contracts shared across the pipeline.

Every reasoning stage produces one of these instead of free-form prose,
so downstream stages consume typed data rather than re-parsing text.
"""
from __future__ import annotations

import time
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Confidence model ────────────────────────────────────────────────────
class ConfidenceLevel(str, Enum):
    VERIFIED = "VERIFIED"
    HIGH_CONFIDENCE = "HIGH_CONFIDENCE"
    INFERENCE = "INFERENCE"
    ASSUMPTION = "ASSUMPTION"
    UNKNOWN = "UNKNOWN"


class Evidence(BaseModel):
    url: str = ""
    source_title: str = ""
    retrieval_date: str = Field(default_factory=lambda: time.strftime("%Y-%m-%d"))
    publication_date: str = ""
    source_type: str = "unknown"  # official_docs | primary_source | government | first_party_repo | secondary | unknown
    excerpt: str = ""
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN


class Claim(BaseModel):
    text: str
    confidence: ConfidenceLevel = ConfidenceLevel.UNKNOWN
    source_type: str = "reasoning"
    evidence: list[Evidence] = Field(default_factory=list)


# ── Premise audit ───────────────────────────────────────────────────────
class PremiseStatus(str, Enum):
    VERIFIED = "VERIFIED"
    LIKELY = "LIKELY"
    UNCERTAIN = "UNCERTAIN"
    FALSE = "FALSE"
    IRRELEVANT = "IRRELEVANT"
    UNNECESSARY = "UNNECESSARY"


class PremiseFinding(BaseModel):
    premise: str
    status: PremiseStatus
    reason: str = ""
    defect_type: str = ""  # false_assumption | contradiction | missing_premise | obsolete_approach |
    # category_error | unnecessary_manual_work | false_dichotomy | circular_reasoning |
    # unsupported_causal_claim | premature_optimization | mistaken_technical_assumption |
    # unnecessary_dependency | outdated_workflow_assumption | wrong_problem


class PremiseAudit(BaseModel):
    findings: list[PremiseFinding] = Field(default_factory=list)

    @property
    def has_material_defect(self) -> bool:
        return any(f.status == PremiseStatus.FALSE for f in self.findings)

    @property
    def defective_findings(self) -> list[PremiseFinding]:
        return [f for f in self.findings if f.status == PremiseStatus.FALSE]


# ── Intent deconstruction ───────────────────────────────────────────────
class IntentAnalysis(BaseModel):
    surface_request: str
    actual_objective: str
    constraints: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    hidden_dependencies: list[str] = Field(default_factory=list)
    success_conditions: list[str] = Field(default_factory=list)
    xy_problem_detected: bool = False
    xy_explanation: str = ""
    proposed_method_defective: bool = False
    correction: Optional[str] = None


# ── Frame breaking ──────────────────────────────────────────────────────
class FrameBreak(BaseModel):
    triggered: bool = False
    reasoning: list[str] = Field(default_factory=list)
    superior_frame: Optional[str] = None


# ── Information gaps / research ─────────────────────────────────────────
class InformationGap(BaseModel):
    requires_research: bool = False
    reasons: list[str] = Field(default_factory=list)
    queries: list[str] = Field(default_factory=list)


class SourceResult(BaseModel):
    title: str = ""
    url: str = ""
    snippet: str = ""
    provider: str = ""
    published_date: str = ""
    source_type: str = "unknown"
    quality_score: float = 0.0


class ResearchFinding(BaseModel):
    query: str
    sources: list[SourceResult] = Field(default_factory=list)
    synthesized_claims: list[Claim] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)


# ── Strategy generation / selection ─────────────────────────────────────
class StrategyCategory(str, Enum):
    DIRECT = "direct"
    AUTOMATION = "automation"
    EXISTING_TOOL = "existing_tool"
    API = "api"
    CLI = "cli"
    DELEGATED = "delegated"
    ELIMINATE = "eliminate"


class StrategyScores(BaseModel):
    correctness: float = 0.5
    success_probability: float = 0.5
    goal_value: float = 0.5
    implementation_effort: float = 0.5  # higher = more effort (cost)
    user_effort: float = 0.5            # higher = more user effort (cost)
    execution_time: float = 0.5         # higher = slower (cost)
    cost: float = 0.5                   # higher = more $ (cost)
    reversibility: float = 0.5          # higher = more reversible (benefit)
    reliability: float = 0.5
    maintainability: float = 0.5
    risk_of_failure: float = 0.5        # higher = riskier (cost)
    unnecessary_complexity: float = 0.0  # higher = worse (cost)


class Strategy(BaseModel):
    id: str
    category: StrategyCategory
    name: str
    description: str
    steps: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    information_requirements: list[str] = Field(default_factory=list)
    scores: StrategyScores = Field(default_factory=StrategyScores)
    expected_utility: float = 0.0


class StrategyComparison(BaseModel):
    strategies: list[Strategy]
    selected_id: str
    rationale: str = ""


# ── Execution ────────────────────────────────────────────────────────────
class ActionClass(str, Enum):
    READ_ONLY = "READ_ONLY"
    REVERSIBLE_WRITE = "REVERSIBLE_WRITE"
    MUTATING = "MUTATING"
    DESTRUCTIVE = "DESTRUCTIVE"
    EXTERNAL_SIDE_EFFECT = "EXTERNAL_SIDE_EFFECT"
    PRIVILEGED = "PRIVILEGED"


class ToolCallRecord(BaseModel):
    tool: str
    input: dict[str, Any] = Field(default_factory=dict)
    action_class: ActionClass = ActionClass.READ_ONLY
    output: Any = None
    error: Optional[str] = None
    duration_s: float = 0.0
    timestamp: float = Field(default_factory=time.time)


class ExecutionPlan(BaseModel):
    strategy_id: str
    steps: list[str]
    tool_calls_planned: list[str] = Field(default_factory=list)


class ExecutionResult(BaseModel):
    plan: ExecutionPlan
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    output: str = ""
    success: bool = False
    error: Optional[str] = None


# ── Validation ───────────────────────────────────────────────────────────
class ValidationIssue(BaseModel):
    question: str
    finding: str
    severity: str = "minor"  # minor | major | blocking


class ValidationResult(BaseModel):
    passed: bool
    answered_actual_goal: bool = True
    issues: list[ValidationIssue] = Field(default_factory=list)
    corrective_action: Optional[str] = None
    confidence: ConfidenceLevel = ConfidenceLevel.INFERENCE


# ── Depth control ────────────────────────────────────────────────────────
class DepthLevel(str, Enum):
    FAST = "FAST"
    STANDARD = "STANDARD"
    DEEP = "DEEP"
    MAX = "MAX"


# ── Top-level agent response ────────────────────────────────────────────
class AgentResponse(BaseModel):
    correction: Optional[str] = None
    answer: str = ""
    actions: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)

    intent: Optional[IntentAnalysis] = None
    premises: Optional[PremiseAudit] = None
    frame: Optional[FrameBreak] = None
    strategy_comparison: Optional[StrategyComparison] = None
    execution: Optional[ExecutionResult] = None
    validation: Optional[ValidationResult] = None

    depth: DepthLevel = DepthLevel.STANDARD
    turns_used: int = 0
    tool_calls_used: int = 0
    model_calls_used: int = 0
    elapsed_s: float = 0.0
    budget_exhausted: bool = False
    loop_detected: bool = False


# ── Capability registry ─────────────────────────────────────────────────
class CapabilityStatus(str, Enum):
    READY = "READY"
    OPTIONAL = "OPTIONAL"
    MISSING = "MISSING"
    ERROR = "ERROR"


class CapabilityCheck(BaseModel):
    name: str
    status: CapabilityStatus
    detail: str = ""


class CapabilityRegistry(BaseModel):
    checks: list[CapabilityCheck] = Field(default_factory=list)

    def get(self, name: str) -> Optional[CapabilityCheck]:
        for c in self.checks:
            if c.name == name:
                return c
        return None

    def is_ready(self, name: str) -> bool:
        c = self.get(name)
        return bool(c and c.status == CapabilityStatus.READY)
