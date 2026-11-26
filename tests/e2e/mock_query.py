"""Independent v0.2 mock contract; no backend imports or local-page filtering."""
from copy import deepcopy

ORDERS = {
    "status": ["pending", "approved", "rejected", "withdrawn"],
    "sandbox_type": ["copilot", "vscode"],
    "provisioning_status": ["awaiting_activation", "awaiting_delivery", "queued", "creating", "initializing",
                            "awaiting_reauthorization", "needs_reconciliation", "failed", "completed"],
    "lifecycle_status": ["starting", "running", "stopping", "stopped", "resuming", "disabled", "deleting", "deleted"],
    "readiness_status": ["not_checked", "not_ready", "manual_verification_required", "ready"],
}


def select(rows, query, kind):
    rows = deepcopy(rows)
    if kind == "resources" and query.get("created_only") == ["true"]:
        rows = [row for row in rows if (row.get("azure_sandbox_id") or "").strip()]
    fields = ("owner_user_id", "request_id", "resource_id", "sandbox_type", "status",
              "provisioning_status", "lifecycle_status", "readiness_status")
    for field in fields:
        if field in query:
            key = "id" if field == "resource_id" or (field == "request_id" and kind == "requests") else field
            rows = [row for row in rows if str(row.get(key)) in query[field]]
    if kind == "applicants":
        search = query.get("q", [""])[0].strip().lower()
        rows = [row for row in rows if search in row["login"].lower()]
        rows.sort(key=lambda row: (row["login"].lower(), row["id"]))
    else:
        rows.sort(key=lambda row: str(row["id"]), reverse=True)
        # Integer request IDs are not lexicographic.
        if kind == "requests":
            rows.sort(key=lambda row: row["id"], reverse=True)
        rows.sort(key=lambda row: row.get("created_at", ""), reverse=True)
        field = query.get("sort_by", [None])[0]
        direction = query.get("sort_order", ["asc"])[0] == "desc"
        if field:
            known = [row for row in rows if field not in ORDERS or row.get(field) in ORDERS[field]]
            unknown = [row for row in rows if row not in known]
            if field == "owner":
                known.sort(key=lambda row: row["owner_user_id"])
                known.sort(key=lambda row: row["owner"].lower(), reverse=direction)
            else:
                known.sort(key=lambda row: ORDERS[field].index(row[field]) if field in ORDERS else row[field],
                           reverse=direction)
            rows = known + unknown
    total = len(rows)
    start = int(query.get("offset", ["0"])[0])
    limit = int(query.get("limit", ["50"])[0])
    return rows[start:start + limit], total


def resource(index=1, **values):
    return {"id": f"00000000-0000-0000-0000-{index:012d}", "request_id": index,
            "owner": "tester", "owner_user_id": 1, "sandbox_type": "copilot",
            "environment_name": f"env-{index:02}", "azure_sandbox_id": f"azure-{index}",
            "device_auth_status": "pat_ready", "provisioning_status": "completed",
            "lifecycle_status": "running", "readiness_status": "manual_verification_required",
            "operation_type": None, "operation_stage": None, "operation_id": None,
            "failed_operation_type": None, "can_refresh_status": True,
            "created_at": f"2026-11-01T00:{index:02}:00Z", **values}


def dataset():
    resources, requests = [], []
    applicants = [{"id": i, "login": f"candidate-{i:02}", "github_user_id": 1000 + i} for i in range(1, 46)]
    applicants.extend([{"id": 101, "login": "target", "github_user_id": 2001},
                       {"id": 102, "login": "TARGET", "github_user_id": 2002},
                       {"id": 103, "login": "literal_%", "github_user_id": 2003}])
    for i in range(1, 46):
        r = resource(i, owner=f"candidate-{i:02}", owner_user_id=i,
                     provisioning_status=ORDERS["provisioning_status"][i % 9],
                     lifecycle_status=ORDERS["lifecycle_status"][i % 8],
                     readiness_status=ORDERS["readiness_status"][i % 4])
        if i in (2, 24):
            r.update(owner="target", owner_user_id=101, provisioning_status="failed",
                     failed_operation_type="initialize", lifecycle_status="running")
        if i == 3:
            r.update(owner="TARGET", owner_user_id=102, provisioning_status="failed")
        if i in (5, 25):
            r.update(sandbox_type="unknown", provisioning_status="unknown",
                     lifecycle_status="unknown", readiness_status="unknown")
        resources.append(r)
        requests.append({"id": i, "owner": r["owner"], "owner_user_id": r["owner_user_id"],
                         "purpose": f"application-{i:02}", "status": "approved",
                         "sandbox_type": r["sandbox_type"], "resource_id": r["id"],
                         "environment_name": r["environment_name"], "delivery_status": r["provisioning_status"],
                         "sandbox_creation_status": "deleted" if r["lifecycle_status"] == "deleted" else "created",
                         "created_at": r["created_at"]})
    for i, (status, creation) in enumerate([
        ("pending", "not_applicable"), ("rejected", "not_applicable"), ("withdrawn", "not_applicable"),
        ("unknown", "not_applicable"), ("approved", "not_created"),
        ("approved", "unknown"), ("approved", "creating"), ("approved", "not_created"),
    ], 46):
        r = None
        if creation != "not_applicable":
            r = resource(i, azure_sandbox_id=None, provisioning_status="awaiting_activation",
                         lifecycle_status="unknown", readiness_status="not_ready", device_auth_status="not_started")
            if creation == "unknown":
                r.update(provisioning_status="needs_reconciliation", failed_operation_type="create",
                         operation_id="original-create")
            elif creation == "creating":
                r.update(operation_type="activate", operation_stage="create_in_flight", provisioning_status="creating")
            elif i == 53:
                r.update(azure_sandbox_id=" \t\n\u3000", reconciliation_candidate_id="candidate-not-verified")
            resources.append(r)
        requests.append({"id": i, "owner": "literal_%", "owner_user_id": 103, "purpose": f"history-{i}",
                         "status": status, "sandbox_type": "copilot", "resource_id": r["id"] if r else None,
                         "delivery_status": r["provisioning_status"] if r else None,
                         "environment_name": r["environment_name"] if r else None,
                         "sandbox_creation_status": creation, "created_at": f"2026-11-01T00:{i:02}:00Z"})
    return requests, resources, applicants
