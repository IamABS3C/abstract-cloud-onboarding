# Seed data for testing the kit (lab only)

Fills a lab Sentinel workspace with realistic synthetic data and content so every area of the kit returns rows. Never
point it at a customer workspace. Used on Abstract's kit-test workspace, which also has a real AMA collector sending CEF
and Syslog.

1. `seed-infra.json`: custom tables on the Analytics, Basic and Auxiliary plans, a DCR writing to SecurityEvent,
   WindowsEvent, AWSCloudTrail, ASimNetworkSessionLogs and those tables, DCR error logs, and Monitoring Metrics Publisher
   for the person seeding. Deploy with `az deployment group create ... --parameters workspaceName= dataCollectionEndpointName= seederPrincipalId=`.
2. `seed_data.py`: sends 77,000 synthetic events (prefix `kitseed-`, documentation IP ranges, AWS account 111122223333)
   timestamped across today (UTC), and writes a ledger of rows sent.
3. `seed_content.py`: a workspace parser over the real Fortinet CEF; enabled rules that read a table directly, through
   that parser, through `_Im_NetworkSession` and through a watchlist; one disabled rule; hunting queries; a watchlist; a
   label-only automation rule; a summary rule on the Basic table.
4. `verify_seed.py`: acceptance. Rows landed per table must equal the ledger, and DCRLogErrors must be empty.
5. `teardown.sh`: prints (or with `--yes` runs) the delete for everything above, plus the storage account and data export.

Table volumes in the kit come from complete UTC days of the Usage table, so seeded volume appears in a kit run made after
00:00 UTC the next day. That run's table profile reads the seeded day.
