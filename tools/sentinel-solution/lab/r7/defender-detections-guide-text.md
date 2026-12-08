# Defender XDR custom detections (PREVIEW)

Text for the customer guides. Do not publish it until the live test in `defender-detections-live-test.md` has passed.

## What it is

Microsoft now recommends custom detections in the Defender portal for new rules. This optional item adds four of the Abstract analytics rules in that form:

| Custom detection | Raises an alert for | Severity |
|---|---|---|
| Abstract Security - High or Critical event (custom detection) | each Abstract event of High or Critical severity | High |
| Abstract Security - Repeated auth failures followed by success (custom detection) | 10 or more failed sign-ins from one address in 10 minutes, then a success | High |
| Abstract Security - Finding (custom detection) | each Abstract finding | Medium |
| Abstract Security - Ingestion errors (custom detection) | events Azure refused on the Abstract stream | Medium |

They run every hour, use the same queries as the analytics rules, and are created turned off.

Data stopped arriving and New source seen stay analytics rules. They compare the last hours with 2 and 14 days of history, and an hourly custom detection reads 4 hours.

This item is in preview, and so is the Microsoft extension it deploys with. No other install choice includes it.

## What differs from the analytics rules

- One run raises at most 150 alerts.
- A finding's alert is always Medium. The analytics rule uses the finding's own severity.
- Defender groups the alerts into incidents. The analytics rules' grouping settings do not apply.
- The Abstract automation rules do not start on these alerts, so the label, ASTRO Verdict and Tune at Source do not run by themselves.

**Use one form of each rule.** With the analytics rule and its custom detection both on, you get duplicate alerts.

## What you need

- Microsoft 365 E5, or another licence that includes Microsoft Defender XDR.
- The Microsoft Sentinel workspace connected to the Microsoft Defender portal, as the primary workspace.
- Abstract data arriving in that workspace.
- For the person who deploys: Contributor on the resource group, Microsoft Sentinel Contributor on the workspace, and Security Administrator in Microsoft Entra ID (or Detection tuning (Manage) in Defender).
- An administrator may have to consent to the Microsoft Graph permission `CustomDetection.ReadWrite.All` for the tool you deploy with. The installer also needs it to show status and to remove the detections.

Without the licence or the connection, do not install this item. The analytics rules do the same job and need neither.

## Turn it on

1. Preview the item. Nothing changes.

   ```
   abstract-sentinel content install --items defender-detections --what-if
   ```

2. Install it. The four detections are created, all off.

   ```
   abstract-sentinel content install --items defender-detections
   ```

3. In the [Defender portal](https://security.microsoft.com), open **Investigation & response > Detection > Custom detection rules** and find the four names that end in "(custom detection)".
4. Open one and run its query in Advanced hunting, to see what it would have raised.
5. In **Microsoft Sentinel > Analytics**, turn off the analytics rule of the same name.
6. Turn on the custom detection.

The next deployment of the solution sets the analytics rules on or off from `enabledAnalyticsRules`. Take the rule out of that list too, or it comes back on.

## Check it

- `abstract-sentinel content status --items defender-detections` shows how many are on, off or missing.
- In the Defender portal, the detection's page shows its last run and the alerts it raised.

## Update it

`abstract-sentinel content update --items defender-detections` replaces the four queries and settings. The installer turns back on any detection that was on, if it can read Defender. The template deployed by itself always sets all four to off. Both replace edits you made in Defender.

## Turn it off or remove it

- To stop one, turn it off on its page in the Defender portal, then turn the analytics rule back on.
- To remove all four:

  ```
  abstract-sentinel remove --items defender-detections
  ```

Deleting the resource group does not remove them, because they belong to the tenant. Without the installer, delete them in the Defender portal.
