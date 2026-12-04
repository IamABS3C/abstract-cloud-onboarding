#!/usr/bin/env python3
"""A stand-in for the Azure CLI, enough for the menu tests: it answers the reads the menus make from a small fixed world
and records every call (argv, and the content of an @parameters file) in $FAKE_AZ_RECORD as one JSON line each.
World: subscription 'Lab' signed in; resource group 'rg-menu' (eastus) holding workspace 'ws-menu' with Sentinel on and
endpoint 'abstract-dce'. Every write succeeds."""
import json
import os
import sys

args = sys.argv[1:]
rec = {"argv": args}
for i, a in enumerate(args):
    if a.startswith("@") and os.path.isfile(a[1:]):
        rec["file"] = json.load(open(a[1:]))
with open(os.environ["FAKE_AZ_RECORD"], "a") as f:
    f.write(json.dumps(rec) + "\n")
SUB = "00000000-0000-0000-0000-000000000001"
RG = "rg-menu"
WS_ID = f"/subscriptions/{SUB}/resourceGroups/{RG}/providers/Microsoft.OperationalInsights/workspaces/ws-menu"


def out(v):
    q = args[args.index("--query") + 1] if "--query" in args else ""
    fmt = args[args.index("-o") + 1] if "-o" in args else "json"
    if fmt == "none":
        return
    if fmt == "tsv":
        if isinstance(v, list):
            print("\n".join("\t".join(map(str, x)) if isinstance(x, list) else str(x) for x in v))
        elif v is not None:
            print(str(v).lower() if isinstance(v, bool) else v)
    else:
        print(json.dumps(v))


j = " ".join(args)
if j.startswith("account show"):
    q = args[args.index("--query") + 1] if "--query" in args else ""
    out({"id": SUB, "name": "Lab", "user.name": "lab@example.com", "tenantId": "t"}.get(q, {"id": SUB}) if q else {"id": SUB})
elif j.startswith("account set") or j.startswith("account list "):
    out([[SUB, "Lab"]] if "list" in j else None)
elif j.startswith("group exists"):
    print("true" if args[args.index("-n") + 1] == RG else "false")
elif j.startswith("group show"):
    out("eastus")
elif j.startswith("group create") or j.startswith("group delete"):
    pass
elif j.startswith("account list-locations"):
    out(["eastus"])
elif j.startswith("resource show"):
    name = args[args.index("-n") + 1] if "-n" in args else ""
    if name == "ws-menu" or "--ids" in args:
        out(WS_ID if "id" in j.split("--query")[-1][:5] else "eastus")
    elif name == "abstract-dce" and "dataCollectionEndpoints" in j:
        out(None)
    else:
        sys.exit(3)
elif j.startswith("resource list"):
    out([] if "dataCollectionRules" in j else [["ws-menu", "eastus"]])
elif j.startswith("rest"):
    out({})
elif j.startswith("deployment group show"):
    sys.exit(3)
elif j.startswith("deployment group what-if"):
    out(["Create", "Create", "NoChange"])
elif j.startswith("deployment group create"):
    out({"state": "Succeeded", "outputs": {}})
elif j.startswith("provider show"):
    out("Registered")
elif j.startswith("ad signed-in-user show"):
    out("11111111-1111-1111-1111-111111111111")
elif j.startswith("role assignment list"):
    out(["Owner"])
elif j.startswith("version"):
    out("2.99.0")
else:
    sys.exit(0)
