# abstract-sentinel 1.2.0 and solution content 4.2.1 (round 10)

All of this ran in the lab subscription with `cli/lab/r10_v120.sh`. No Abstract key or Abstract account id was used,
`createAbstractDestination` was false, and nothing reached an Abstract tenant. Every group and app is logged in
`created-objects.md`, and all were deleted and read back as gone.

## A deployment without the Sentinel automation role (defect 7)

Group `abs-r10-v120n-12080452` was a new group with a new workspace. The 1.2.0 template ran there with
`deployPlaybookAutomationRules` true and no Microsoft Sentinel Automation Contributor for Azure Security Insights, as a
command-line deployment would run it.

- The deployment `r7-full-1` ended **Failed** after 8 min 3 s.
- The one nested deployment that failed was `abstract-sentinel-playbook-automation`, on both of its automation rules,
  with "Missing required permissions for Microsoft Sentinel on the playbook resource".
- Every other nested deployment Succeeded: the content, the three playbooks, their grants, the API connector, the data
  plane, both family rules and Content hub.
- What exists afterwards: the three playbooks, and the automation rule Label Abstract incidents. The two playbook
  automation rules do not exist.

The portal form leaves these two rules out when it finds no grant (`build_forms.py`). `template.yml` and the parameter's
description now say both.

## Fresh install (defect 2 and the content)

Group `abs-r10-v120-12080502` was a new group with a new workspace, Content hub on, and no Abstract key. The template's
sha256 was `bbf87c40…`. The Sentinel automation role was granted by the template (`grantSentinelAutomationRole`), as
the form does.

- The what-if before the deployment listed Create 103.
- The deployment Succeeded in 522 s.
- The read-back found **106 of 106**: every Create, plus the three playbook grants.
- **The versions check (defect 2).** The nested record `abstract-sentinel-content` carries the inner content template's
  hash, not the full template's. Measured on the norole group: 7482368297661629945, against 5112935762047764029 from
  calculateTemplateHash on the full file. 1.1.0 read that difference as an older version. The installed 1.2.0 tool, with
  `versions` on this group, printed `content  template bbf87c40  template bbf87c40  installed` and "Every installed item
  is the latest."

## Upgrade over the published template

Group `abs-r10-v120u-12080502` took two deployments:

1. The template published on absec-destinations main at 979bceb, sha256 `a45d5083…`. It Succeeded in 553 s.
2. The 1.2.0 template, `bbf87c40…`, deployed over it. Its what-if listed Modify 86, NoChange 17 and Ignore 1, with no
   Delete and no Create. It Succeeded in 98 s.

## ARM guide what-if

Group `abs-r10-whatif-12080503` was a workspace with Sentinel. It ran the read-only what-if for
`docs/public/sentinel-arm`: Create 69, Ignore 2, recorded in `tools/sentinel_guides/arm_proof.json`. Nothing was
deployed.
