#!/usr/bin/env python3
"""Lab only. Read the lab app's secret from Key Vault and the solution lab's DCR from Azure, then run one sender with them in
its environment. Nothing is printed or written except the sender's own output.

  run_send.py <resource-group> [--dcr <rule-name>] <sender.py> [sender args...]

--dcr sends to another Data Collection Rule on the same endpoint (a family rule such as abstract-dcr-endpoint);
the default is the main rule, abstract-dcr.
"""
import os
import subprocess
import sys


def az(*args):
    return subprocess.run(["az", *args, "-o", "tsv"], check=True, capture_output=True, text=True).stdout.strip()


args = sys.argv[1:]
rg = args.pop(0)
dcr = "abstract-dcr"
if args and args[0] == "--dcr":
    dcr = args[1]
    args = args[2:]
sender, rest = args[0], args[1:]
env = dict(os.environ)
env["AZ_TENANT_ID"] = az("account", "show", "--query", "tenantId")
env["AZ_CLIENT_ID"] = "a10c8499-b4ec-4a78-b683-6336c3ff572a"
env["AZ_CLIENT_SECRET"] = az("keyvault", "secret", "show", "--vault-name", "abssentv20425", "-n", "abstract-sentinel-client-secret", "--query", "value")
env["DCE_URL"] = az("monitor", "data-collection", "endpoint", "show", "-g", rg, "-n", "abstract-dce", "--query", "logsIngestion.endpoint")
env["DCR_ID"] = az("monitor", "data-collection", "rule", "show", "-g", rg, "-n", dcr, "--query", "immutableId")
sys.exit(subprocess.run([sys.executable, sender, *rest], env=env).returncode)
