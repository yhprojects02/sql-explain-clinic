from typing import Any, List, Optional
from pydantic import BaseModel, Field


class PresetPlan(BaseModel):
    id: str
    label: str
    summary: str
    sqlSnippet: str
    planJson: str


class DiagnoseRequest(BaseModel):
    presetId: Optional[str] = "custom"
    queryLabel: Optional[str] = "Custom Query Plan"
    sqlSnippet: Optional[str] = ""
    planJson: str
    save: Optional[bool] = True


class Finding(BaseModel):
    severity: str
    rule: str
    nodeType: str
    relation: str
    metric: str
    impact: str
    remediation: str
    suggestedSql: str = ""


class PlanNodeSummary(BaseModel):
    depth: int
    nodeType: str
    relation: str
    exclusiveMs: float
    inclusiveMs: float
    timeSharePct: float
    planRows: int
    actualRows: int
    actualLoops: int
    estimateDriftX: float
    sharedHit: int
    sharedRead: int
    extraDetail: str
    status: str


class PlanMetrics(BaseModel):
    planningMs: float
    executionMs: float
    totalNodes: int
    criticalCount: int
    warningCount: int
    bufferHitPct: float
    sharedHits: int
    sharedReads: int


class DiagnoseResponse(BaseModel):
    queryLabel: str
    verdict: str
    healthScore: int = Field(ge=0, le=100)
    metrics: PlanMetrics
    findings: List[Finding]
    nodes: List[PlanNodeSummary]
    remediationSql: str
    storageMode: str = "memory"


class HistoryRow(BaseModel):
    id: int
    presetId: str
    queryLabel: str
    verdict: str
    healthScore: int
    executionMs: float
    bottleneckCount: int
    bufferHitPct: float
    createdAt: str
