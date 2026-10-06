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

## Next

1. **Prove a Launch Stack deploy end to end.** Launch the multi-source master from its README: it is the
   riskiest, because its nested child stacks are fetched from the bucket. Also try one Region other than
   us-east-1.
2. **Live canaries.** Deploy one template per cloud in the test accounts from the public repo and tear it
   down. This was skipped at cutover.
3. **More AWS templates from the Launchpad:** GuardDuty, Network Firewall, EKS, Security Hub, Config, a
   metrics role, an S3 export role, and dead-letter-queue alarms.
4. **Google Cloud public docs:** port the data-flow, troubleshooting and identity pages that the old GCP
   repo had.
5. **Part 3: bulk integrations.** Read each deployed template's outputs through its `abstract:` block, and
   create the Abstract integrations through `/v2/configurations/validate` then `/v2/configurations/`.
   Many sources at once, QA1 first. Needs its own spec.
6. **Part 4: environment and release.** Run the dev container in DevPod, Codespaces and Claude cloud
   environments; run CI on the same image; and let `pnpm release` publish the public repo, so publish and
   release become one step.

## Retire

These are left over from the first design. Nothing customers see depends on them.

| Folder | What it was | What to do |
|---|---|---|
| `corpus/`, `ci/validate_corpus.py` | The YAML corpus that once generated everything. Only its schema remains, so the CI job validates nothing | Remove the job and both folders |
| `generators/`, `dist/cloud-onboarding.html` | The single-page site and the Notion sync. The app replaced the site | Remove, along with the CI step that regenerates the site |
| `assets/` | Early diagram and Notion assets. `tools/diagrams/assets` replaced them | Remove |
| `export/` | Now holds only the restricted-name list (`.public-deny-names`, never committed) | Keep the folder for the list, or move the list's default path |

## Known gaps in the app

None of these affect customers today.

- Some end-to-end checks would pass with zero items. They need minimum counts.
- The release's public-bucket preflight treats a failed lookup as "allowed". The end-to-end check still
  catches a blocked bucket, but only after deploy.
- `app/infra/scripts/screens.ts`, the screenshot script, still drives the old pages.
- Staff page paths are case-sensitive in the sign-in gate.
- The Internal tab matches notes to a template by substring, so a template whose id prefixes another's
  also lists the other's notes.
