"""The playbook's source catalog.

A recommendation is shown only when proof.json holds a measured landing for that source.
proof.json is {"sources": {id: {table, rows_sent, rows_landed, refused, run, evidence}},
"facts": {key: {value, evidence}}}. `refused` counts rows the DCR reported as errors
(DCRLogErrors); rows_sent - rows_landed can differ when an event matches no lane.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path


@dataclass(frozen=True)
class Option:
    where: str
    table: str
    gives: str
    costs: str
    lights: list[str]
    recommended: bool = False
    lane: str | None = None
    lake_categories: list[str] = field(default_factory=list)  # event.category values a data-lake choice sends; measured in categories.json


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    family: str
    default_table: str
    keep_on_microsoft: bool = False
    reason: str | None = None
    options: list[Option] = field(default_factory=list)
    no_lake_reason: str | None = None  # why this source has no data-lake option
    corpus: str | None = None  # parsed corpus (categories.json) the lake categories were measured on


ANALYTICS = "Analytics-tier price per GB"
NO_RULES = "No analytics rules run on it"
LAKE = "AbstractLake_CL"
ABS = "AbstractEventLogs_CL"


def _lake(categories: list[str], gives: str, costs: str = NO_RULES, lights: list[str] | None = None) -> Option:
    return Option("Data lake", LAKE, gives, costs, lights or ["Hunting"], lake_categories=categories)


def _csl(rec_gives: str, lane: str, lights: list[str], lake_gives: str, lake_costs: str = "No analytics rules run on it, so keep threat logs out", cats: list[str] | None = None) -> list[Option]:
    return [
        Option("Microsoft's CommonSecurityLog", "CommonSecurityLog", rec_gives, ANALYTICS, lights, True, lane),
        Option("ASIM network sessions", "ASimNetworkSessionLogs", "Normalized rows every ASIM rule reads, alongside your other firewalls", "Microsoft's solution for this vendor reads CommonSecurityLog, not this", ["ASIM rules"]),
        _lake(cats or ["network"], lake_gives, lake_costs, ["Hunting", "KQL jobs"]),
    ]


def _web(name: str) -> list[Option]:
    return [
        Option("ASIM web sessions", "ASimWebSessionLogs", f"{name} rows next to every other proxy, in one table the ASIM web rules read", ANALYTICS, ["ASIM rules"], True),
        Option("Abstract table only", ABS, f"{name} next to every other source, with Abstract's own rules", "Microsoft's ASIM web rules can't read it", ["Abstract rules"]),
        _lake(["web"], f"{name} is high volume: about 1/50th of the price for lookback"),
    ]


SOURCES: list[Source] = [
    Source("check-point", "Check Point", "Firewalls", "CommonSecurityLog", options=_csl(
        "Microsoft's Check Point solution, the ASIM network parsers, and behaviour analytics keyed on the device vendor",
        "csl-cef", ["Check Point solution", "Network Session Essentials", "UEBA"],
        "Allowed-traffic logs at about 1/50th of the price, which Microsoft rates suitable for the lake", cats=["network", "web"])),
    Source("palo-alto", "Palo Alto", "Firewalls", "CommonSecurityLog", options=_csl(
        "Microsoft's Palo Alto content and the ASIM network parsers read the same rows",
        "csl-cef", ["Palo Alto solution", "Network Session Essentials", "UEBA"],
        "Allowed-traffic logs at about 1/50th of the price, for lookback")),
    Source("fortinet", "Fortinet", "Firewalls", "CommonSecurityLog", options=_csl(
        "Microsoft's Fortinet solution reads these rows, built from the FortiGate fields Abstract already parsed",
        "csl-acs", ["Fortinet solution", "UEBA"],
        "Allowed-traffic logs at about 1/50th of the price, for lookback")),
    Source("cisco-asa", "Cisco ASA", "Firewalls", "CommonSecurityLog", options=_csl(
        "Microsoft's Cisco ASA content reads these rows, with the ASA message id and severity pulled out of the line",
        "csl-acs", ["Cisco ASA solution", "Network Session Essentials", "UEBA"],
        "Connection build and teardown logs at about 1/50th of the price, for lookback")),
    Source("f5-big-ip-asm", "F5 BIG-IP ASM", "Firewalls", "CommonSecurityLog", options=_csl(
        "Microsoft's F5 content reads these rows, one per web application firewall event",
        "csl-acs", ["F5 solution"],
        "Allowed requests at about 1/50th of the price, for lookback")),
    Source("crowdstrike-hosts", "CrowdStrike hosts", "Endpoint", "CrowdStrikeHostsV2_CL", options=[
        # Not a default since 2026-11-27: no rule or workbook of Microsoft's CrowdStrike solution reads CrowdStrikeHostsV2_CL,
        # only its CrowdStrike union parser does (research/sentinel-table-coverage-market.md, section 4.3).
        Option("Microsoft's CrowdStrike hosts table", "CrowdStrikeHostsV2_CL", "The host inventory table Microsoft's CrowdStrike connector fills; only the solution's CrowdStrike parser reads it, no rule or workbook does", ANALYTICS, ["CrowdStrike parser"], False, "crowdstrike-hosts"),
        Option("Abstract table only", ABS, "Hosts next to every other source, with Abstract's own rules", "Microsoft's CrowdStrike content can't read it", ["Abstract rules"]),
    ]),
    Source("crowdstrike-process", "CrowdStrike process", "Endpoint", "ASimProcessEventLogs", options=[
        Option("ASIM process events", "ASimProcessEventLogs", "Process starts normalized with every other endpoint source, so one ASIM rule covers them all", ANALYTICS, ["ASIM process rules"]),
        Option("Abstract table only", ABS, "Process events next to every other source, with Abstract's own rules", "Microsoft's ASIM process rules can't read it", ["Abstract rules"]),
    ]),
    Source("okta", "Okta", "Identity", "OktaV2_CL", options=[
        Option("Microsoft's Okta table", "OktaV2_CL", "Microsoft's Okta rules, workbook and behaviour analytics, unchanged", ANALYTICS, ["9 rules", "Workbook", "UEBA"], True, "okta"),
        Option("Abstract table only", ABS, "One table for every source, with Abstract's own rules", "Microsoft's Okta content can't read it", ["Abstract rules"]),
        _lake(["process"], "About 1/50th of the price, kept for investigations"),
    ]),
    Source("entra-id", "Entra ID", "Identity", "Left on Microsoft", keep_on_microsoft=True,
           reason="Microsoft's Entra ID connectors are free for this data, so sending it through Abstract only adds cost.",
           options=[
               Option("Keep Microsoft's connector", "SigninLogs", "Sign-in and audit logs at no ingestion cost, with every Microsoft identity rule", "Abstract doesn't reduce this source; Abstract can still take a copy for cross-source detection", ["Free ingestion", "All Entra content"]),
               Option("Through Abstract", ABS, "Entra events next to your other sources, with Abstract's own rules", "You pay for data Microsoft would have ingested free", ["Abstract rules"]),
           ]),
    Source("user-changes", "User changes", "Identity", "ASimUserManagementActivityLogs", options=[
        Option("ASIM user management", "ASimUserManagementActivityLogs", "Account creation, deletion and group changes normalized across identity sources", ANALYTICS, ["ASIM user rules"], True, "asim-user-management"),
        Option("Abstract table only", ABS, "Account changes next to every other source, with Abstract's own rules", "Microsoft's ASIM user rules can't read it", ["Abstract rules"]),
    ]),
    Source("aws-cloudtrail", "AWS CloudTrail", "Cloud", "AWSCloudTrail", options=[
        Option("Microsoft's AWS table", "AWSCloudTrail", "Microsoft's AWS rules and workbooks, built from the original CloudTrail record", ANALYTICS, ["AWS solution", "UEBA"], True, "aws-cloudtrail"),
        Option("ASIM audit events", "ASimAuditEventLogs", "Normalized with every other audit source", "Microsoft's AWS content reads AWSCloudTrail", ["ASIM rules"]),
        _lake(["iam"], "Cheap retention for IAM events"),
    ]),
    Source("azure-activity", "Azure activity", "Cloud", "Left on Microsoft", keep_on_microsoft=True,
           reason="Microsoft's Azure activity connector is free for this data, so sending it through Abstract only adds cost.",
           options=[
               Option("Keep Microsoft's connector", "AzureActivity", "The subscription activity log at no ingestion cost, with Microsoft's Azure rules", "Abstract doesn't reduce this source; Abstract can still take a copy for cross-source detection", ["Free ingestion", "Azure content"]),
               Option("Through Abstract", ABS, "Azure activity next to your other cloud sources, with Abstract's own rules", "You pay for data Microsoft would have ingested free", ["Abstract rules"]),
           ]),
    Source("infoblox-dns", "Infoblox DNS", "Network services", "Syslog", options=[
        Option("Syslog", "Syslog", "The raw line, as Microsoft's Infoblox connector stores it", "Needs the Infoblox parser for every query", ["Infoblox parser"], True, "syslog"),
        Option("ASIM DNS activity", "ASimDnsActivityLogs", "Every ASIM DNS rule and hunting query, across your other DNS servers", ANALYTICS, ["ASIM DNS rules"]),
    ]),
    Source("infoblox-dhcp", "Infoblox DHCP", "Network services", "Syslog", options=[
        Option("Syslog", "Syslog", "The raw lease line, as Microsoft's Infoblox connector stores it", "Needs the Infoblox parser for every query", ["Infoblox parser"], True, "syslog"),
        Option("ASIM DHCP events", "ASimDhcpEventLogs", "Leases normalized with other DHCP servers", "Infoblox lines are taken by the Syslog lane first, so only other DHCP sources land here", ["ASIM rules"], False, "asim-dhcp"),
    ]),
    Source("linux-nutanix", "Linux and Nutanix", "Network services", "Syslog", options=[
        Option("Syslog", "Syslog", "The standard Syslog table: Microsoft's Linux content and Nutanix queries work on it", ANALYTICS, ["Linux content", "UEBA"], True, "syslog"),
        Option("Abstract table only", ABS, "One table for every source, with Abstract's own rules", "Microsoft's Linux content can't read it", ["Abstract rules"]),
        _lake(["host"], "Routine system logs at about 1/50th of the price"),
    ]),
    Source("zscaler", "Zscaler", "Web and proxy", "ASimWebSessionLogs", options=_web("Zscaler")),
    Source("netskope", "Netskope", "Web and proxy", "ASimWebSessionLogs", options=_web("Netskope")),
    Source("squid", "Squid", "Web and proxy", "ASimWebSessionLogs", options=_web("Squid")),
    Source("windows-security-events", "Windows security events", "Windows", "Left on Microsoft's agent", keep_on_microsoft=True,
           reason="Microsoft's Defender for Servers allowance of 500 MB per server per day applies to Microsoft's agent, not to events sent this way.",
           options=[
               Option("Keep Microsoft's agent", "SecurityEvent", "Your Defender for Servers allowance of 500 MB per server per day stays free", "Abstract doesn't reduce this source; Abstract can still take a copy for cross-source detection", ["Free allowance", "All Windows content"]),
               Option("Through Abstract", "SecurityEvent", "Filtering and enrichment before it lands", "The free allowance may not apply to events sent this way", ["Filtering"]),
           ]),
    Source("abstract-findings", "Abstract findings", "Abstract", "ASimAlertEventLogs", options=[
        Option("ASIM alert events", "ASimAlertEventLogs", "One Sentinel incident per finding, through the Abstract finding rule", "Findings are small: a few MB a day", ["Incidents", "Abstract finding rule"], True, "asim-alert"),
        Option("Abstract table only", ABS, "Findings next to the events that raised them", "No incident until you write a rule", ["Hunting"]),
    ]),
    Source("everything-else", "Everything else", "Abstract", "Abstract table or data lake", options=[
        Option("Abstract table", ABS, "Every source with no Microsoft table, searchable next to the rest, with Abstract's own rules", "Microsoft's content can't read it", ["Abstract rules", "Hunting"]),
    ]),
]


# Source -> parsed corpus in categories.json. A source with no corpus, or whose corpus carries no
# event.category, has no lake option: the lake route would match nothing.
CORPUS = {
    "check-point": "checkpoint", "palo-alto": "panw", "fortinet": "fortigate", "cisco-asa": "cisco-asa",
    "f5-big-ip-asm": "f5", "okta": "okta", "aws-cloudtrail": "cloudtrail", "linux-nutanix": "linux",
    "zscaler": "zscaler", "netskope": "netskope", "squid": "squid",
}
MIN_CORPUS_EVENTS = 10  # a lake option needs a corpus at least this large
_MEASURED = json.loads((Path(__file__).resolve().parent / "categories.json").read_text(encoding="utf-8"))["corpora"]
NO_LAKE_REASON = {
    "crowdstrike-hosts": "No measured event categories for this source: the parsed corpus holds detections and events, not host inventory.",
    "crowdstrike-process": "No measured event categories for this source: the CrowdStrike corpus carries no process category.",
    "user-changes": "No measured event categories for this source yet: no parsed corpus.",
    "infoblox-dns": "Its events carry no event.category, so a lake route would match nothing.",
    "infoblox-dhcp": "Its events carry no event.category, so a lake route would match nothing.",
    "abstract-findings": "Findings are a few MB a day and feed the finding rule, so there is nothing worth moving to the lake.",
    "everything-else": "No single event category covers these sources, so there is nothing to route on.",
}


def corpus_events(corpus: str | None) -> int:
    return sum(_MEASURED.get(corpus or "", {}).values())


def _with_lake_rule(s: Source) -> Source:
    reason = NO_LAKE_REASON.get(s.id)
    corpus = CORPUS.get(s.id)
    if reason is None and corpus is not None and corpus_events(corpus) < MIN_CORPUS_EVENTS:
        reason = f"Measured on only {corpus_events(corpus)} events; a lake route needs a corpus of at least {MIN_CORPUS_EVENTS}."
    if reason is None:
        return replace(s, corpus=corpus)
    return replace(s, corpus=corpus, no_lake_reason=reason, options=[o for o in s.options if o.where != "Data lake"])


SOURCES = [_with_lake_rule(s) for s in SOURCES]


def catalog_json(sources: list[Source] | None = None) -> list[dict]:
    """SOURCES as plain JSON-able dicts, for window.CATALOG."""
    return [asdict(s) for s in (SOURCES if sources is None else sources)]


def load_proof(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_lane_names(content_dir: str | Path) -> set[str]:
    d = Path(content_dir)
    lanes = {l["name"] for l in json.loads((d / "native-lanes.generated.json").read_text())["lanes"]}
    vendors = {v["name"] for v in json.loads((d / "native-vendors.json").read_text())["vendors"]}
    return lanes | vendors


def validate(sources: list[Source], proof: dict, lanes: set[str]) -> list[str]:
    """Problems, as strings. Empty means every recommendation is backed by a measured landing."""
    measured = proof.get("sources", {})
    problems: list[str] = []
    for s in sources:
        if s.keep_on_microsoft and not (s.reason and s.reason.strip()):
            problems.append(f"{s.id}: keep_on_microsoft needs a reason")
        recs = [o for o in s.options if o.recommended]
        if len(recs) > 1:
            problems.append(f"{s.id}: {len(recs)} recommended options, at most one")
        for o in s.options:
            if o.lane is not None and o.lane not in lanes:
                problems.append(f"{s.id}: lane {o.lane!r} is not a solution lane")
        for o in recs:
            p = measured.get(s.id)
            if not p:
                problems.append(f"{s.id}: recommended option {o.where!r} has no proof entry")
                continue
            if p.get("table") != o.table:
                problems.append(f"{s.id}: proof table {p.get('table')!r} differs from recommended table {o.table!r}")
            if not p.get("rows_landed", 0) > 0:
                problems.append(f"{s.id}: proof shows no rows landed")
            if p.get("refused", 0):
                problems.append(f"{s.id}: proof shows refused rows")
    return problems
