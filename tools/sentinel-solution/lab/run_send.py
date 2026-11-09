#!/usr/bin/env python3
"""Lab only. Read the lab app's secret from Key Vault and the solution lab's DCR from Azure, then run one sender with them in
its environment. Nothing is printed or written except the sender's own output.

  run_send.py <resource-group> <sender.py> [sender args...]
"""
import os
import subprocess
import sys


def az(*args):
    return subprocess.run(["az", *args, "-o", "tsv"], check=True, capture_output=True, text=True).stdout.strip()


rg, sender, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
env = dict(os.environ)
env["AZ_TENANT_ID"] = az("account", "show", "--query", "tenantId")
env["AZ_CLIENT_ID"] = "a10c8499-b4ec-4a78-b683-6336c3ff572a"
env["AZ_CLIENT_SECRET"] = az("keyvault", "secret", "show", "--vault-name", "abssentv20425", "-n", "abstract-sentinel-client-secret", "--query", "value")
env["DCE_URL"] = az("monitor", "data-collection", "endpoint", "show", "-g", rg, "-n", "abstract-dce", "--query", "logsIngestion.endpoint")
env["DCR_ID"] = az("monitor", "data-collection", "rule", "show", "-g", rg, "-n", "abstract-dcr", "--query", "immutableId")
sys.exit(subprocess.run([sys.executable, sender, *rest], env=env).returncode)
