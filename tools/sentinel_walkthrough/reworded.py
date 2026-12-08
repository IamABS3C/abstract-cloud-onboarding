"""Sentences the two Sentinel guides quote from text they do not own, each reworded by a person.

The guides never say "only", "first" or "best". Text the guides own is written without them, and the build refuses a page
that still has one (page.gate). Some text is quoted: the template's descriptions, the workbooks' guidance, the older
by-hand and ARM guides. Each such phrase has an entry here, the exact words and what the guide says instead. There are no word
rules: a new quoted sentence with one of those words stops the build until someone adds its line.
"""
REWORDED = [
    # the by-hand guide (tools/sentinel_guides/manual.py) and the component reference (tools/sentinel_playbook/manual_steps.py)
    ("The portal shows it only once; the Secret ID is not the value.", "The portal shows it once. The Secret ID is not the value."),
    ("the role assignment gives it one role on the rule only.", "the role assignment gives it one role, on the rule."),
    ("Register an application: the name and Single tenant only.", "Register an application: the name, and Single tenant under Supported account types."),
    ("so a rejected row shows up only in", "so a rejected row does not show in the response. It shows in"),
    ("Abstract sends a source's events to Sentinel only once a route connects them.", "Abstract sends a source's events to Sentinel through a route that connects the two."),
    ("so it keeps only what its vendor-table routes take,", "so it keeps what its vendor-table routes take and drops the rest,"),
    ("Monitoring Metrics Publisher, on the Data Collection Rule only", "Monitoring Metrics Publisher, on the Data Collection Rule"),
    # the ARM guide (tools/sentinel_guides/arm.py)
    ("Holds the Abstract API key the playbooks read. Only with keyVaultMode Create.", "Holds the Abstract API key. Made with keyVaultMode Create."),
    ("The Abstract API key, as a secret. Only with keyVaultMode Create or Existing.", "The Abstract API key, as a secret. Made with keyVaultMode Create or Existing."),
    ("A new workspace. Only with createWorkspace true.", "A new workspace. Made with createWorkspace true."),
    ("The lake table on the Auxiliary plan. Only with lakeTableName and lakeCategories.", "The lake table on the Auxiliary plan. Made with lakeTableName and lakeCategories."),
    # the vendor catalog (tools/sentinel_playbook/catalog.py)
    ("only the solution's CrowdStrike parser reads it, no rule or workbook does", "the solution's CrowdStrike parser reads it; no rule or workbook does"),
    # the workbooks' guidance (tools/sentinel-solution/content/workbooks)
    ("Every table in the workspace, not only Abstract's: billable", "Every table in the workspace, Abstract's and the others: billable"),
    ("From SentinelHealth, which exists only when Auditing and health monitoring is on in Sentinel settings.", "From SentinelHealth, a table that exists once Auditing and health monitoring is on in Sentinel settings."),
    ("in the second half of the time range as in the first.", "in the second half of the time range as in the earlier half."),
    ("the first grid matches it to a name.", "the grid at the top matches it to a name."),
    ("MTTD is first activity (the incident's FirstActivityTime,", "MTTD runs from the earliest activity (the incident's FirstActivityTime,"),
    ("A pair with 0 matches is real only when both tables hold data: the Tables present column says so.", "A pair with 0 matches counts when both tables hold data, which the Tables present column says."),
    ("Commitment tiers cover Analytics only (", "Commitment tiers cover the Analytics plan and no other ("),
    ("Basic keeps simple log alerts only;", "Basic keeps simple log alerts and no other kind;"),
    ("Detections to move first are counted on", "The detections to move early are counted on"),
    ("what in this workspace depends on features only Microsoft's platform provides, each counted from the tenant.", "What in this workspace depends on features of Microsoft's own platform, each counted from the tenant."),
    ("Abstract capabilities each scenario relies on are cited in the facts file; none is priced here, because Abstract's price is not public in this repository.", "Abstract's own price is not part of these figures; ask Abstract for it."),
    ("The comparison report that the Abstract installer writes (compare.py, run from a repository checkout) adds the analytics rules and hunting queries that read each source and the content each Content hub solution ships.",
     "The rules and hunting queries that read each source are in the installer's comparison report. See the Sentinel Discovery guide for what that report needs."),
    # the Discovery template (templates/azure/azure-destination-sentinel-discovery/template.yml)
    ("It is only read.", "The run reads it and changes nothing in it."),
    ("Only with sendToAbstract: the HTTPS SAS URL of the container Abstract gave you. It needs write permission on that container only.", "With sendToAbstract: the HTTPS SAS URL of the container Abstract gave you. It needs write permission on that container and nothing else."),
    ("The output container only", "The output container"),
    ("are charged per GB scanned and only CommonSecurityLog and Syslog are read there, for deviceDays.", "are charged per GB scanned. Of those, the run reads CommonSecurityLog and Syslog, for deviceDays."),
    ("Runs the read-only Sentinel inventory inside Azure and writes the report to a storage account in this resource group.", "Runs the Sentinel inventory inside Azure, which reads and changes nothing in the workspace, and writes the report to a storage account in this resource group."),
]
