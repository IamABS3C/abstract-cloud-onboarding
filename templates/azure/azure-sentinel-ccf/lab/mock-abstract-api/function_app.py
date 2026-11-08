"""Lab-only stand-in for Abstract's GET /v1/insights/, so a Sentinel RestApiPoller has an endpoint Azure can reach.
QA1 is Tailscale-only and production is off-limits. Serves the records captured from QA1 in the API spec's
x-abstract-live-example (2026-09-12), verbatim. Requires both Abstract headers, so a 200 proves the connector sent them.
Every call is logged (query string only, never the key) for the poll evidence in Application Insights.
"""
import json
import logging
import pathlib

import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
RECORDS = json.loads((pathlib.Path(__file__).parent / "insights.json").read_text())
EXPECTED_KEY = "lab-only-not-a-real-abstract-key"
EXPECTED_ACCOUNT = "lab-vendor-account"


@app.route(route="v1/insights", methods=["GET"])
def insights(req: func.HttpRequest) -> func.HttpResponse:
    auth, acct = req.headers.get("Authorization", ""), req.headers.get("X-AS-Vendor-Account-ID", "")
    ok = auth == f"Bearer {EXPECTED_KEY}" and acct == EXPECTED_ACCOUNT
    logging.info("ABSTRACT_MOCK ok=%s auth_scheme=%s acct_ok=%s query=%s", ok, auth.split(" ")[0] if auth else "none", acct == EXPECTED_ACCOUNT, dict(req.params))
    if not ok:
        return func.HttpResponse('{"detail":"Not authenticated"}', status_code=401, mimetype="application/json")
    page, size = int(req.params.get("page_number", 1)), int(req.params.get("page_size", 10))
    start = (page - 1) * size
    return func.HttpResponse(json.dumps({"insights": RECORDS[start:start + size],
                                         "metadata": {"total_count": len(RECORDS), "page_size": size, "page_number": page}}),
                             mimetype="application/json")
