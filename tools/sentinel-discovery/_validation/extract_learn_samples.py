"""Pull the first 200 sample response of each Learn REST page verbatim into fixtures/learn/<name>.json.
Run: python3 -I extract_learn_samples.py [name ...]   (names limit the pull; needs network to learn.microsoft.com)"""
import json, re, html, urllib.request, sys, os
PAGES = {
 'workspace_get': 'https://learn.microsoft.com/en-us/rest/api/loganalytics/workspaces/get?view=rest-loganalytics-2025-07-01',
 'tables_list': 'https://learn.microsoft.com/en-us/rest/api/loganalytics/tables/list-by-workspace?view=rest-loganalytics-2025-07-01',
 'linked_services_list': 'https://learn.microsoft.com/en-us/rest/api/loganalytics/linked-services/list-by-workspace?view=rest-loganalytics-2025-07-01',
 'subscriptions_list': 'https://learn.microsoft.com/en-us/rest/api/resources/subscriptions/list?view=rest-resources-2022-12-01',
 'onboarding_states_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/sentinel-onboarding-states/list?view=rest-securityinsights-2025-09-01',
 'data_connectors_list_ga': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/data-connectors/list?view=rest-securityinsights-2025-09-01',
 'data_connectors_list_preview': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/data-connectors/list?view=rest-securityinsights-2025-07-01-preview',
 'data_connector_definitions_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/data-connector-definitions/list?view=rest-securityinsights-2025-09-01',
 'content_packages_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/content-packages/list?view=rest-securityinsights-2025-09-01',
 'product_packages_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/product-packages/list?view=rest-securityinsights-2025-09-01',
 'content_templates_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/content-templates/list?view=rest-securityinsights-2025-09-01',
 'alert_rules_list_ga': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/alert-rules/list?view=rest-securityinsights-2025-09-01',
 'alert_rules_list_preview': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/alert-rules/list?view=rest-securityinsights-2025-07-01-preview',
 'dcr_list': 'https://learn.microsoft.com/en-us/rest/api/monitor/data-collection-rules/list-by-subscription?view=rest-monitor-2024-03-11',
 'dce_list': 'https://learn.microsoft.com/en-us/rest/api/monitor/data-collection-endpoints/list-by-subscription?view=rest-monitor-2024-03-11',
 'dcra_list_by_rule': 'https://learn.microsoft.com/en-us/rest/api/monitor/data-collection-rule-associations/list-by-rule?view=rest-monitor-2024-03-11',
 'arg_resources': 'https://learn.microsoft.com/en-us/rest/api/azureresourcegraph/resourcegraph/resources/resources?view=rest-azureresourcegraph-resourcegraph-2024-04-01',
 'la_query_response': 'https://learn.microsoft.com/en-us/azure/azure-monitor/logs/api/response-format',
 'saved_searches_list': 'https://learn.microsoft.com/en-us/rest/api/loganalytics/saved-searches/list-by-workspace?view=rest-loganalytics-2025-07-01',
 'data_exports_list': 'https://learn.microsoft.com/en-us/rest/api/loganalytics/data-exports/list-by-workspace?view=rest-loganalytics-2025-07-01',
 'sentinel_settings_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/product-settings/list?view=rest-securityinsights-2025-09-01',
 'watchlists_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/watchlists/list?view=rest-securityinsights-2025-09-01',
 'automation_rules_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/automation-rules/list?view=rest-securityinsights-2025-09-01',
 'recommendations_list': 'https://learn.microsoft.com/en-us/rest/api/securityinsights/get-recommendations/list?view=rest-securityinsights-2025-07-01-preview',
 'summary_logs_list': 'https://learn.microsoft.com/en-us/rest/api/loganalytics/summary-logs/list-by-workspace?view=rest-loganalytics-2025-07-01',
 'workbooks_list_by_subscription': 'https://learn.microsoft.com/en-us/rest/api/application-insights/workbooks/list-by-subscription?view=rest-application-insights-2023-06-01',
}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'learn')
os.makedirs(out, exist_ok=True)
dec = json.JSONDecoder()
only = set(sys.argv[1:])
for name, url in PAGES.items():
    if only and name not in only:
        continue
    t = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60).read().decode()
    t = re.sub(r'<script.*?</script>|<style.*?</style>', '', t, flags=re.S)
    s = html.unescape(re.sub(r'<[^>]+>', ' ', t))
    m = re.search(r'Status code:\s*200\s*', s) or re.search(r'HTTP/1\.1 200 OK.*?charset=utf-8\s*', s, re.S)
    if not m:
        print(name, 'NO 200 SAMPLE'); continue
    i = s.index('{', m.end())
    obj, _ = dec.raw_decode(s[i:])
    json.dump(obj, open(os.path.join(out, name + '.json'), 'w'), indent=1)
    n = len(obj.get('value', [])) if isinstance(obj, dict) else '-'
    print(f'{name}: ok, value items={n}  <- {url}')
