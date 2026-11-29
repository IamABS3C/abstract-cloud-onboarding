"""Pinned QA1 client shim: re-exports the Sentinel simulation harness client (base URL + tenant IXu3wzoGTW hard-coded)."""
import os, sys
H = '/Users/mherbert/Documents/GitHub/abstract-customer-os/report-output/sentinel-destination-2026-11-07/simulation/harness'
sys.path.insert(0, H)
from qa1 import api, form, TENANT, BASE  # noqa
assert TENANT == 'IXu3wzoGTW' and BASE == 'https://api.qa1.abstractsecurity.dev'
