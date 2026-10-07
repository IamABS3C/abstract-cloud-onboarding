# Roadmap

The design behind this work is in `docs/superpowers/specs/`, and the implementation plans are in
`docs/superpowers/plans/`.

## Done

| What | Pull requests |
|---|---|
| **Part 1: one repo, one template standard.** Every AWS, Azure and Google Cloud template moved into one folder per template, with `template.yml`, the CLI, CI and the publish gates | #22–#26 |
| **Cutover.** Published the fresh public repo `abstract-cloud-templates`. The old repos are archived and their links still work, frozen | — |
| **Part 2: the onboarding app on `template.yml`.** Public pages for customers, staff pages behind Cognito, the Launch Stack bucket, and a release that verifies the public repo and runs end-to-end checks | #27 |
| **Branded diagrams for every template.** Official cloud and Abstract icons, and a check that each diagram draws only what the code builds | #28 |
| **AWS Launch Stack and the chooser.** Buttons on every AWS template that can be one click, a fixed bucket name, a one-click multi-source master, and "Choose your AWS template" | #29 |
| **Guided setup.** A step-by-step setup page for AWS, Azure and Google Cloud that asks a few questions and lists the templates to deploy, in order, from the same guide data as `docs/public/<cloud>/GUIDE.md` | #31 |
| **Retired the first design's leftovers.** Removed `corpus/`, `ci/`, `generators/`, `dist/` and `assets/` and their CI job and step, and closed the app's known gaps: minimum counts in the end-to-end checks, a public-bucket preflight that fails closed, a current screenshot script, a case-insensitive staff sign-in gate, whole-id note matching on the Internal tab, and a header that fits a 390 px phone | #33 |
| **Launch Stack proven end to end, and the bugs it found fixed.** Every S3 source stack failed to create its bucket before its queue policy existed (#34). The multi-source master could not deploy a second copy or Region (#39), accepted prefixes too long for S3 (#40), and could never attach WAF logging (#41). Proven 2026-10-07 from the public bucket: the master in us-east-1 (Route 53, S3 access logs, WAF) and us-west-2 (Route 53), each child validated by Abstract (acme) with one shared External ID, a wrong ID refused, and a real record collected by an integration built from the outputs | #34, #39–#41 |
| **Eight more AWS templates from the Launchpad:** GuardDuty, Network Firewall, Config, Security Hub, EKS, a metrics role, an S3 export role and dead-letter alarms. Five canaried live | #36 |
| **Google Cloud public docs:** data flow, troubleshooting and identity, rewritten for the guided setup | #32 |
| **Google Cloud clean-up that never reads a refused lookup as "nothing there"** | #35 |
| **Shareable plan links for customers,** in the app and in every `GUIDE.md` | #38 |
| **One-command release.** `pnpm release` publishes the public repo first, after every check that can stop it | #37 |

## Next

1. **Part 3: create the Abstract integrations from what was deployed.** Draft spec:
   `docs/superpowers/specs/2026-10-07-part3-bulk-integrations-design.md`. AWS tests run on acme (QA1
   cannot assume AWS roles); the first scope and the tenants it may write to still need a decision.
2. **Canaries for the rest.** GuardDuty, Network Firewall and EKS need a detector, a firewall or a
   cluster; one Azure and one Google Cloud template from the public repo.
3. **Part 4: the dev container in Codespaces and DevPod.** Needs the `codespace` scope on `gh`
   (`gh auth refresh -h github.com -s codespace`); DevPod needs Docker running locally.
4. **Launch Stack buttons for the new AWS templates** once each has a canary.

## Retire

These are left over from the first design. Nothing customers see depends on them.

| Folder | What it was | What to do |
|---|---|---|
| `export/` | Now holds only the restricted-name list (`.public-deny-names`, never committed) | Keep the folder for the list, or move the list's default path |
