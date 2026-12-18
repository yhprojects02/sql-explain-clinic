import json
import re
from typing import Any, Dict, List, Set, Tuple

from app.models import DiagnoseResponse, Finding, PlanMetrics, PlanNodeSummary


FILTER_COL_RE = re.compile(r"\(([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:=|>=|<=|>|<|IN|LIKE|ILIKE|IS)")


def _extract_columns(expr: str) -> List[str]:
    if not expr:
        return []
    cols: List[str] = []
    for match in FILTER_COL_RE.findall(expr):
        col = match.strip()
        if col.upper() not in ("AND", "OR", "NOT", "NULL", "TRUE", "FALSE") and col not in cols:
            cols.append(col)
    return cols[:3]


def _extract_sort_cols(sort_keys: Any) -> List[str]:
    if not isinstance(sort_keys, list):
        return []
    cols: List[str] = []
    for item in sort_keys:
        token = str(item).strip().split()[0].split(".")[-1].strip("()")
        if re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", token) and token not in cols:
            cols.append(token)
    return cols[:3]


def parse_explain_json(raw_json: str) -> Tuple[Dict[str, Any], float, float]:
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON input: {exc.msg} (line {exc.lineno})") from exc

    if isinstance(parsed, list):
        if not parsed or not isinstance(parsed[0], dict):
            raise ValueError("Expected a non-empty JSON array containing a PostgreSQL EXPLAIN object.")
        root = parsed[0]
    elif isinstance(parsed, dict):
        root = parsed
    else:
        raise ValueError("EXPLAIN payload must be a JSON array or object.")

    plan = root.get("Plan")
    if not isinstance(plan, dict):
        raise ValueError("Missing top-level 'Plan' object in EXPLAIN JSON.")

    planning_ms = float(root.get("Planning Time", 0.0) or 0.0)
    exec_ms = float(root.get("Execution Time", 0.0) or 0.0)
    if exec_ms <= 0.0:
        loops = int(plan.get("Actual Loops", 1) or 1)
        exec_ms = float(plan.get("Actual Total Time", 0.0) or 0.0) * loops
    return plan, round(planning_ms, 2), round(exec_ms, 2)


def analyze_plan(
    query_label: str,
    raw_plan_json: str,
    storage_mode: str = "memory",
) -> DiagnoseResponse:
    root_plan, planning_ms, execution_ms = parse_explain_json(raw_plan_json)

    nodes: List[PlanNodeSummary] = []
    findings: List[Finding] = []
    sql_fixes: List[str] = []
    seen_sql: Set[str] = set()

    total_shared_hits = 0
    total_shared_reads = 0

    def add_fix(sql_stmt: str) -> None:
        cleaned = sql_stmt.strip()
        if cleaned and cleaned not in seen_sql:
            seen_sql.add(cleaned)
            sql_fixes.append(cleaned)

    def walk(node: Dict[str, Any], depth: int, parent_type: str = "") -> None:
        nonlocal total_shared_hits, total_shared_reads

        node_type = str(node.get("Node Type", "Unknown"))
        relation = str(node.get("Relation Name") or node.get("Index Name") or node.get("Alias") or "—")
        loops = max(1, int(node.get("Actual Loops", 1) or 1))
        inclusive_ms = float(node.get("Actual Total Time", 0.0) or 0.0) * loops

        children = node.get("Plans") if isinstance(node.get("Plans"), list) else []
        child_time = 0.0
        for ch in children:
            ch_loops = max(1, int(ch.get("Actual Loops", 1) or 1))
            child_time += float(ch.get("Actual Total Time", 0.0) or 0.0) * ch_loops
        exclusive_ms = max(0.0, inclusive_ms - child_time)

        plan_rows = max(0, int(node.get("Plan Rows", 0) or 0))
        actual_rows = max(0, int(node.get("Actual Rows", 0) or 0))
        rows_removed = max(0, int(node.get("Rows Removed by Filter", 0) or 0))

        shared_hit = int(node.get("Shared Hit Blocks", 0) or 0)
        shared_read = int(node.get("Shared Read Blocks", 0) or 0)
        if depth == 0:
            total_shared_hits = shared_hit
            total_shared_reads = shared_read

        if plan_rows == 0 and actual_rows == 0:
            drift_x = 1.0
        else:
            drift_x = max(actual_rows, 1) / max(plan_rows, 1)
            if drift_x < 1.0:
                drift_x = 1.0 / drift_x

        time_share = round((exclusive_ms / execution_ms) * 100.0, 1) if execution_ms > 0 else 0.0
        node_status = "ok"
        details: List[str] = []

        if node_type == "Seq Scan":
            scanned = (actual_rows + rows_removed) * loops
            filter_expr = str(node.get("Filter") or "")
            if scanned >= 10_000 or (rows_removed >= 5_000 and rows_removed > actual_rows * 4):
                node_status = "critical"
                cols = _extract_columns(filter_expr)
                col_clause = ", ".join(cols) if cols else "your_filter_column"
                idx_name = f"idx_{relation}_{'_'.join(cols) if cols else 'filter'}"[:60]
                fix = f"CREATE INDEX CONCURRENTLY {idx_name} ON {relation} ({col_clause});"
                add_fix(fix)
                findings.append(
                    Finding(
                        severity="critical",
                        rule="SEQ_SCAN_LARGE_FILTER",
                        nodeType=node_type,
                        relation=relation,
                        metric=f"{scanned:,} rows scanned ({rows_removed:,} discarded)",
                        impact=f"Sequential scan on '{relation}' read {scanned:,} rows and discarded {rows_removed:,} via filter {filter_expr or '(table filter)'}, consuming {exclusive_ms:.1f} ms.",
                        remediation=f"Add a selective B-tree index on '{relation}' covering ({col_clause}) to eliminate full-table reads.",
                        suggestedSql=fix,
                    )
                )
                details.append(f"Filter discarded {rows_removed:,} rows")

        if node_type == "Sort":
            space_type = str(node.get("Sort Space Type") or "")
            space_kb = int(node.get("Sort Space Used", 0) or 0)
            sort_method = str(node.get("Sort Method") or "")
            if space_type.lower() == "disk" or "external" in sort_method.lower():
                node_status = "critical"
                sort_cols = _extract_sort_cols(node.get("Sort Key"))
                details.append(f"Disk spill ({space_kb:,} kB)")
                fix_wm = "SET LOCAL work_mem = '64MB'; -- Verify against max_connections"
                add_fix(fix_wm)
                target_rel = relation if relation != "—" else _find_child_relation(node)
                if sort_cols and target_rel != "—":
                    idx_name = f"idx_{target_rel}_{'_'.join(sort_cols)}"[:60]
                    idx_sql = f"CREATE INDEX CONCURRENTLY {idx_name} ON {target_rel} ({', '.join(sort_cols)});"
                    add_fix(idx_sql)
                findings.append(
                    Finding(
                        severity="critical",
                        rule="DISK_SORT_SPILL",
                        nodeType=node_type,
                        relation=target_rel,
                        metric=f"{sort_method or 'External Sort'} ({space_kb:,} kB on disk)",
                        impact=f"Sort exceeded work_mem and spilled {space_kb:,} kB to temporary disk files, adding {exclusive_ms:.1f} ms of I/O overhead.",
                        remediation="Align a composite index with the ORDER BY key to avoid sorting altogether, or raise session work_mem for batch queries.",
                        suggestedSql=fix_wm,
                    )
                )

        if node_type == "Hash":
            batches = int(node.get("Hash Batches", 1) or 1)
            if batches > 1:
                if node_status == "ok":
                    node_status = "warning"
                details.append(f"{batches} hash batches (temp spill)")
                fix = "SET LOCAL work_mem = '64MB'; -- Avoid multi-batch hash spill"
                add_fix(fix)
                findings.append(
                    Finding(
                        severity="warning",
                        rule="HASH_BATCH_SPILL",
                        nodeType=node_type,
                        relation=relation,
                        metric=f"{batches} batches",
                        impact=f"Hash table split into {batches} batches on disk because build-side rows exceeded work_mem.",
                        remediation="Reduce build-side rows with a tighter WHERE predicate or increase work_mem for this query.",
                        suggestedSql=fix,
                    )
                )

        if parent_type == "Nested Loop" and loops >= 500 and inclusive_ms >= 20.0:
            node_status = "critical" if loops >= 2000 else "warning"
            details.append(f"Executed {loops:,} loops")
            index_cond = str(node.get("Index Cond") or node.get("Filter") or "")
            cols = _extract_columns(index_cond)
            col_clause = ", ".join(cols) if cols else "join_key"
            fix = f"CREATE INDEX CONCURRENTLY idx_{relation}_{'_'.join(cols) if cols else 'join'} ON {relation} ({col_clause});"
            if relation != "—":
                add_fix(fix)
            findings.append(
                Finding(
                    severity="critical" if loops >= 2000 else "warning",
                    rule="NESTED_LOOP_AMPLIFICATION",
                    nodeType=node_type,
                    relation=relation,
                    metric=f"{loops:,} loops ({inclusive_ms:.1f} ms total)",
                    impact=f"Inner node '{node_type}' on '{relation}' ran {loops:,} times inside a Nested Loop, amplifying per-lookup latency to {inclusive_ms:.1f} ms.",
                    remediation="Ensure the join column is indexed or refresh table statistics so the planner switches to a Hash Join for bulk matches.",
                    suggestedSql=fix if relation != "—" else "",
                )
            )

        if drift_x >= 10.0 and max(plan_rows, actual_rows) >= 100 and relation != "—":
            if node_status == "ok":
                node_status = "warning"
            details.append(f"Est. off {drift_x:.0f}x")
            fix = f"ANALYZE {relation};"
            add_fix(fix)
            findings.append(
                Finding(
                    severity="warning",
                    rule="ROW_ESTIMATE_DRIFT",
                    nodeType=node_type,
                    relation=relation,
                    metric=f"Plan {plan_rows:,} vs Actual {actual_rows:,} ({drift_x:.1f}x)",
                    impact=f"Planner estimated {plan_rows:,} rows on '{relation}' but observed {actual_rows:,} rows ({drift_x:.1f}x off), risking suboptimal join strategies.",
                    remediation=f"Run ANALYZE on '{relation}' to refresh pg_statistic histograms, or create multivariate statistics for correlated columns.",
                    suggestedSql=fix,
                )
            )

        if node_type == "Index Only Scan":
            heap_fetches = int(node.get("Heap Fetches", 0) or 0)
            total_actual = actual_rows * loops
            if heap_fetches >= 500 and total_actual > 0 and (heap_fetches / total_actual) >= 0.2:
                if node_status == "ok":
                    node_status = "warning"
                details.append(f"{heap_fetches:,} heap fetches")
                fix = f"VACUUM (ANALYZE) {relation};"
                if relation != "—":
                    add_fix(fix)
                findings.append(
                    Finding(
                        severity="warning",
                        rule="INDEX_ONLY_HEAP_FETCHES",
                        nodeType=node_type,
                        relation=relation,
                        metric=f"{heap_fetches:,} heap fetches",
                        impact=f"Index Only Scan on '{relation}' fell back to {heap_fetches:,} heap page fetches because the visibility map is stale.",
                        remediation=f"Run VACUUM (ANALYZE) on '{relation}' and tune autovacuum_vacuum_scale_factor for high-churn tables.",
                        suggestedSql=fix if relation != "—" else "",
                    )
                )

        nodes.append(
            PlanNodeSummary(
                depth=depth,
                nodeType=node_type,
                relation=relation,
                exclusiveMs=round(exclusive_ms, 2),
                inclusiveMs=round(inclusive_ms, 2),
                timeSharePct=time_share,
                planRows=plan_rows,
                actualRows=actual_rows,
                actualLoops=loops,
                estimateDriftX=round(drift_x, 1),
                sharedHit=shared_hit,
                sharedRead=shared_read,
                extraDetail=" · ".join(details) if details else "Healthy operator",
                status=node_status,
            )
        )

        for ch in children:
            walk(ch, depth + 1, node_type)

    walk(root_plan, 0)

    total_blocks = total_shared_hits + total_shared_reads
    buffer_hit_pct = round((total_shared_hits / total_blocks) * 100.0, 1) if total_blocks > 0 else 100.0
    if total_shared_reads >= 200 and buffer_hit_pct < 90.0:
        findings.append(
            Finding(
                severity="warning",
                rule="LOW_BUFFER_HIT_RATIO",
                nodeType="Buffer Pool",
                relation="shared_buffers",
                metric=f"{buffer_hit_pct:.1f}% hit ({total_shared_reads:,} disk reads)",
                impact=f"Query read {total_shared_reads:,} 8kB pages from disk ({buffer_hit_pct:.1f}% shared buffer hit ratio), causing high storage latency.",
                remediation="Reduce scanned pages using covering indexes so the hot working set fits inside shared_buffers.",
                suggestedSql="",
            )
        )

    sev_rank = {"critical": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: sev_rank.get(f.severity, 3))

    critical_count = sum(1 for f in findings if f.severity == "critical")
    warning_count = sum(1 for f in findings if f.severity == "warning")

    score = 100 - (critical_count * 28) - (warning_count * 12)
    if execution_ms >= 500:
        score -= 10
    elif execution_ms >= 200:
        score -= 5
    score = max(5, min(100, score))

    if critical_count > 0:
        verdict = "CRITICAL_SLOW"
    elif warning_count > 0:
        verdict = "NEEDS_TUNING"
    else:
        verdict = "OPTIMAL_PLAN"

    remediation_sql = (
        "\n".join(sql_fixes)
        if sql_fixes
        else "-- No DDL or session tuning required. Execution plan is already optimal."
    )

    return DiagnoseResponse(
        queryLabel=query_label,
        verdict=verdict,
        healthScore=score,
        metrics=PlanMetrics(
            planningMs=planning_ms,
            executionMs=execution_ms,
            totalNodes=len(nodes),
            criticalCount=critical_count,
            warningCount=warning_count,
            bufferHitPct=buffer_hit_pct,
            sharedHits=total_shared_hits,
            sharedReads=total_shared_reads,
        ),
        findings=findings,
        nodes=nodes,
        remediationSql=remediation_sql,
        storageMode=storage_mode,
    )


def _find_child_relation(node: Dict[str, Any]) -> str:
    for ch in node.get("Plans") or []:
        rel = ch.get("Relation Name")
        if rel:
            return str(rel)
        nested = _find_child_relation(ch)
        if nested != "—":
            return nested
    return "—"
