"""Pinned QA1 client shim: re-exports the Sentinel simulation harness client (base URL + tenant IXu3wzoGTW hard-coded).

The harness lives in the abstract-customer-os repo (report-output/sentinel-destination-2026-11-07/simulation). Point
SENTINEL_SIM_ROOT at that simulation folder, or ABSTRACT_CUSTOMER_OS at the repo root; nothing machine-specific is baked in.
"""
import os, sys
SIM = os.environ.get('SENTINEL_SIM_ROOT') or os.path.join(
    os.environ.get('ABSTRACT_CUSTOMER_OS', os.path.join(os.path.expanduser('~'), 'Documents', 'GitHub', 'abstract-customer-os')),
    'report-output', 'sentinel-destination-2026-11-07', 'simulation')
H = os.path.join(SIM, 'harness')
if not os.path.isdir(H):
    sys.exit(f'simulation harness not found at {H}: set SENTINEL_SIM_ROOT or ABSTRACT_CUSTOMER_OS')
sys.path.insert(0, H)
from qa1 import api, form, TENANT, BASE  # noqa: E402,F401
assert TENANT == 'IXu3wzoGTW' and BASE == 'https://api.qa1.abstractsecurity.dev'
