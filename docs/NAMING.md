# Naming

One convention for every template, on every cloud, in the app, the template repos and the docs.

## Template names

`<What it collects, sends or sets up>[, <variant>]`

- Sentence case, six words at most, no verbs, no "Abstract".
- The format (Bicep, CloudFormation, Terraform) is not in the name; it is shown beside it.
- A variant follows a comma only when there is more than one of the same thing:
  `Audit logs, one folder` · `Sentinel destination, app by script` · `S3 log sources, Terraform`.

## Kinds, always in this order

| Kind | Means |
| --- | --- |
| Set up first | Needed before anything else: the logging project, the Event Hub, Data Access settings |
| Source | Sends logs to Abstract |
| Access | Credentials or roles Abstract signs in with |
| Destination | Abstract sends data to you |
| Monitoring | Tells you when a pipeline stops |
| Archive | Keeps a copy of logs in your cloud |

## Resources the templates create

`abstract-<thing>[-<role>]`, lower case: `abstract-audit-logs` (topic), `abstract-audit-logs-sub`
(subscription), `abstract-org-audit-sink` (sink), `abstract-pubsub-reader` (service account),
`abstract-dce` / `abstract-dcr` (Azure). Never rename a deployed resource to follow this: most
renames replace the resource.

## Ids

`<cloud>.<service>.<variant>`, as in `app/catalog/entries.yml`. Ids are permanent: the app's
page addresses, the corpus and the Notion registry all key on them.

## Where the names live

`app/catalog/entries.yml` is the only place a template name is written. The app, the template
repo READMEs (`export/gen_public_readmes.py`) and the GCP walkthrough are generated from it.
