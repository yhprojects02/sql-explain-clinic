import json
from typing import List
from app.models import PresetPlan


def get_presets() -> List[PresetPlan]:
    einvoice_plan = [
        {
            "Plan": {
                "Node Type": "Limit",
                "Plan Rows": 50,
                "Actual Rows": 50,
                "Actual Loops": 1,
                "Actual Total Time": 481.4,
                "Shared Hit Blocks": 3120,
                "Shared Read Blocks": 4890,
                "Plans": [
                    {
                        "Node Type": "Sort",
                        "Sort Key": ["created_at DESC"],
                        "Sort Method": "top-N heapsort",
                        "Sort Space Used": 42,
                        "Sort Space Type": "Memory",
                        "Plan Rows": 320,
                        "Actual Rows": 50,
                        "Actual Loops": 1,
                        "Actual Total Time": 481.2,
                        "Shared Hit Blocks": 3120,
                        "Shared Read Blocks": 4890,
                        "Plans": [
                            {
                                "Node Type": "Seq Scan",
                                "Relation Name": "einvoice_submissions",
                                "Alias": "e",
                                "Filter": "((tenant_id = 42) AND (status = 'SUBMITTED'))",
                                "Plan Rows": 320,
                                "Actual Rows": 13440,
                                "Actual Loops": 1,
                                "Rows Removed by Filter": 248560,
                                "Actual Total Time": 468.9,
                                "Shared Hit Blocks": 3120,
                                "Shared Read Blocks": 4890,
                            }
                        ],
                    }
                ],
            },
            "Planning Time": 1.15,
            "Execution Time": 482.10,
        }
    ]

    property_sort_plan = [
        {
            "Plan": {
                "Node Type": "Sort",
                "Sort Key": ["published_at DESC", "asking_price ASC"],
                "Sort Method": "external merge",
                "Sort Space Used": 38400,
                "Sort Space Type": "Disk",
                "Plan Rows": 84000,
                "Actual Rows": 82100,
                "Actual Loops": 1,
                "Actual Total Time": 914.6,
                "Shared Hit Blocks": 1820,
                "Shared Read Blocks": 11420,
                "Plans": [
                    {
                        "Node Type": "Seq Scan",
                        "Relation Name": "property_listings",
                        "Alias": "p",
                        "Filter": "((state_code = 'JHR') AND (is_active = true))",
                        "Plan Rows": 84000,
                        "Actual Rows": 82100,
                        "Actual Loops": 1,
                        "Rows Removed by Filter": 96400,
                        "Actual Total Time": 342.1,
                        "Shared Hit Blocks": 1820,
                        "Shared Read Blocks": 11420,
                    }
                ],
            },
            "Planning Time": 0.92,
            "Execution Time": 915.40,
        }
    ]

    webhook_nloop_plan = [
        {
            "Plan": {
                "Node Type": "Nested Loop",
                "Join Type": "Inner",
                "Plan Rows": 180,
                "Actual Rows": 2400,
                "Actual Loops": 1,
                "Actual Total Time": 317.8,
                "Shared Hit Blocks": 19400,
                "Shared Read Blocks": 420,
                "Plans": [
                    {
                        "Node Type": "Index Only Scan",
                        "Relation Name": "webhook_endpoints",
                        "Index Name": "idx_webhook_endpoints_active",
                        "Plan Rows": 180,
                        "Actual Rows": 2400,
                        "Actual Loops": 1,
                        "Heap Fetches": 1890,
                        "Actual Total Time": 14.2,
                        "Shared Hit Blocks": 2100,
                        "Shared Read Blocks": 110,
                    },
                    {
                        "Node Type": "Index Scan",
                        "Relation Name": "webhook_deliveries",
                        "Index Name": "idx_webhook_deliveries_created",
                        "Index Cond": "(endpoint_id = webhook_endpoints.id)",
                        "Plan Rows": 1,
                        "Actual Rows": 1,
                        "Actual Loops": 2400,
                        "Actual Total Time": 0.12,
                        "Shared Hit Blocks": 17300,
                        "Shared Read Blocks": 310,
                    },
                ],
            },
            "Planning Time": 1.48,
            "Execution Time": 318.25,
        }
    ]

    optimal_plan = [
        {
            "Plan": {
                "Node Type": "Limit",
                "Plan Rows": 20,
                "Actual Rows": 20,
                "Actual Loops": 1,
                "Actual Total Time": 1.81,
                "Shared Hit Blocks": 248,
                "Shared Read Blocks": 1,
                "Plans": [
                    {
                        "Node Type": "Index Only Scan",
                        "Relation Name": "einvoice_submissions",
                        "Index Name": "idx_einvoice_tenant_status_created",
                        "Index Cond": "((tenant_id = 42) AND (status = 'SUBMITTED'))",
                        "Plan Rows": 20,
                        "Actual Rows": 20,
                        "Actual Loops": 1,
                        "Heap Fetches": 0,
                        "Actual Total Time": 1.74,
                        "Shared Hit Blocks": 248,
                        "Shared Read Blocks": 1,
                    }
                ],
            },
            "Planning Time": 0.34,
            "Execution Time": 1.84,
        }
    ]

    return [
        PresetPlan(
            id="einvoice-seq-scan",
            label="E-Invoice Ledger Seq Scan",
            summary="Full sequential scan discarding 248k rows on einvoice_submissions with 42x stale planner row estimate.",
            sqlSnippet="SELECT id, doc_no, total_myr, created_at\nFROM einvoice_submissions\nWHERE tenant_id = 42 AND status = 'SUBMITTED'\nORDER BY created_at DESC LIMIT 50;",
            planJson=json.dumps(einvoice_plan, indent=2),
        ),
        PresetPlan(
            id="property-disk-sort",
            label="Property Listings Disk Sort",
            summary="External merge sort spilling 38 MB to temporary disk on Johor active listings with low buffer hit ratio.",
            sqlSnippet="SELECT id, title, asking_price, published_at\nFROM property_listings\nWHERE state_code = 'JHR' AND is_active = true\nORDER BY published_at DESC, asking_price ASC;",
            planJson=json.dumps(property_sort_plan, indent=2),
        ),
        PresetPlan(
            id="webhook-nested-loop",
            label="Webhook Outbox Nested Loop",
            summary="Inner delivery scan executes 2,400 loops while Index Only Scan suffers 1,890 stale-visibility heap fetches.",
            sqlSnippet="SELECT e.url, d.status_code, d.latency_ms\nFROM webhook_endpoints e\nJOIN webhook_deliveries d ON d.endpoint_id = e.id\nWHERE e.is_active = true;",
            planJson=json.dumps(webhook_nloop_plan, indent=2),
        ),
        PresetPlan(
            id="optimal-covering-index",
            label="Covering Index-Only Lookup",
            summary="Well-tuned composite index delivering 20 rows in 1.84 ms with zero heap fetches and 99.6% cache hits.",
            sqlSnippet="SELECT id, doc_no, created_at\nFROM einvoice_submissions\nWHERE tenant_id = 42 AND status = 'SUBMITTED'\nORDER BY created_at DESC LIMIT 20;",
            planJson=json.dumps(optimal_plan, indent=2),
        ),
    ]
