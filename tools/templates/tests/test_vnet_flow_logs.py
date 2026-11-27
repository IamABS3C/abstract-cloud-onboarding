"""azure-source-vnet-flow-logs builds exactly the path the Azure Network Flow Log integration reads.

azure_network_flow 0.1.1 (main.py) takes a storage queue message, base64-decodes it, parses JSON, keeps only
eventType Microsoft.Storage.BlobCreated, and reads data.url. eventType is the Event Grid schema's field name (the
CloudEvents schema calls it type), so the subscription must deliver the Event Grid schema, filtered to Blob Created
in the container Network Watcher writes virtual network flow logs to. The lab run on 2026-11-27 read a real
message off the queue (lab-evidence/azure-source-vnet-flow-logs).
"""
import json
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
FOLDER = REPO / "templates" / "azure" / "azure-source-vnet-flow-logs"
CONTAINER = "insights-logs-flowlogflowevent"


def _arm() -> dict:
    return json.loads((FOLDER / "azuredeploy.json").read_text(encoding="utf-8"))


def _resources(node: dict) -> list[dict]:
    r = node.get("resources", [])
    return list(r.values()) if isinstance(r, dict) else r


def _one(arm: dict, rtype: str) -> dict:
    found = [r for r in _resources(arm) if r["type"] == rtype]
    assert len(found) == 1, rtype
    return found[0]


def test_the_event_subscription_feeds_the_queue_in_the_schema_the_integration_reads():
    arm = _arm()
    sub = _one(arm, "Microsoft.EventGrid/systemTopics/eventSubscriptions")["properties"]
    assert sub["eventDeliverySchema"] == "EventGridSchema"
    assert sub["filter"]["includedEventTypes"] == ["Microsoft.Storage.BlobCreated"]
    assert sub["filter"]["subjectBeginsWith"] == "[format('/blobServices/default/containers/{0}/', variables('flowLogContainer'))]"
    assert sub["destination"]["endpointType"] == "StorageQueue"
    assert arm["variables"]["flowLogContainer"] == CONTAINER


def test_the_flow_logs_are_vnet_flow_logs_in_the_network_watcher_group():
    arm = _arm()
    module = _one(arm, "Microsoft.Resources/deployments")
    assert "networkWatcherResourceGroup" in module["resourceGroup"]
    inner = module["properties"]["template"]
    flow = _one(inner, "Microsoft.Network/networkWatchers/flowLogs")
    assert flow["properties"]["format"] == {"type": "JSON", "version": 2}
    assert "virtualNetworkIds" in json.dumps(flow["copy"])


def test_the_storage_account_allows_the_connection_string_the_integration_signs_in_with():
    account = _one(_arm(), "Microsoft.Storage/storageAccounts")["properties"]
    assert account["allowSharedKeyAccess"] is True
    assert account["allowBlobPublicAccess"] is False


def test_outputs_fill_the_integration_fields():
    t = yaml.safe_load((FOLDER / "template.yml").read_text(encoding="utf-8"))
    assert t["abstract"]["integration"] == "azure_network_flow"
    assert t["abstract"]["parameters_from_outputs"] == {"container_name": "outputs.containerName",
                                                        "queue_name": "outputs.queueName"}
