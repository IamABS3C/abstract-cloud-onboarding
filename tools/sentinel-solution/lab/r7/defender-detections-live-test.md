# Live test for the Defender custom detections

The item has never run in a Defender tenant. Its PR stays a draft until every step here has passed.

## What the tenant needs

1. Microsoft 365 E5, or another licence with Microsoft Defender XDR, active and with at least one unit.
2. One Microsoft Sentinel workspace connected to the Defender portal as the **primary** workspace.
3. The Abstract solution installed in that workspace, with its analytics rules off.
4. A test user with Contributor on the resource group, Microsoft Sentinel Contributor on the workspace, and Security Administrator.
5. Admin consent for `CustomDetection.ReadWrite.All` for the client that deploys (Azure CLI, or Microsoft Graph PowerShell for status and remove). Microsoft does not document which permission the extension itself checks, so record what the first deployment asks for.
6. For the test event: an app with Monitoring Metrics Publisher on the main Data Collection Rule, and its secret in the environment.

## Steps

Run from the repository root in a PowerShell 7 session. Fill in the three values.

```powershell
$rg = '<resource group>'; $ws = '<workspace>'; $sub = '<subscription id>'
Import-Module ./templates/azure/_cli/abstract-sentinel/AbstractSentinel.psd1 -Force
$common = @('--items', 'defender-detections', '--base', "$PWD/templates/azure", '--subscription', $sub, '--resource-group', $rg, '--workspace', $ws)
```

1. **Deploy.** `Invoke-AbstractSentinel content install @common`
   Pass: the deployment succeeds. If it fails, keep the exact error of each `abstract-defender-*` deployment.
2. **See four, all off.** `Invoke-AbstractSentinel content status @common`
   Pass: `0 on, 4 off, 0 missing`, and the Defender portal lists the same four under Custom detection rules. Check that Ingestion errors is there: its one entity is an Azure resource, which Microsoft's own packaging does not accept alone.
3. **Open each one.** Compare its entities, custom details, title and hourly frequency with the piece's `azuredeploy.json`, and run its query in Advanced hunting.
   Pass: no error, and nothing dropped. Look at the custom details in particular: Microsoft Learn says the Bicep preview does not support them, while Microsoft's own packages ship them.
4. **Turn on** Repeated auth failures followed by success in the portal.
5. **Get an alert.** Set `AZ_TENANT_ID`, `AZ_CLIENT_ID`, `AZ_CLIENT_SECRET`, `DCE_URL` and `DCR_ID`, then run:
   `python3 tools/sentinel-solution/lab/send_test_events.py r10-live <okta-sample.json> bruteforce`
   Pass: after the next hourly run there is one alert with the address, the user and FailureCount, dated at the sign-in. Record how long it took, and whether the next run raises it again.
6. **Update.** `Invoke-AbstractSentinel content update @common`
   Pass: status then shows `1 on, 3 off, 0 missing`.
7. **Remove.** `Invoke-AbstractSentinel content remove @common`
   Pass: the portal lists none of the four, and the installer's remove, run again, says there is nothing to remove.
