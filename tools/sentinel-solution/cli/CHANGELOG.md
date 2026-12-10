# abstract-sentinel release notes

Each version is published as the tag `abstract-sentinel-v<version>` of the destinations repository, with the asset
`manifest.json.sha256`. A published version never changes: any change to the installer's files is a new version.
`release_cli.py` reads the section of the version it releases as the release notes.

## 1.2.2

- The assessment and comparison report uses the price, reduction and keep values it is given. compare.py's
  --price-per-gb, --reduction-pct and --keep-pct changed its own copy of the catalog, not the one its queries were filled
  from, so every figure stayed at 4.3, 30 and 20. `abstract-sentinel discovery compare` and `discovery assessment` now take
  the same three options (on the command line they apply to that run; `settings new` or `settings save` with them
  writes them to the settings file, which the menu reads as discovery.pricePerGb, reductionPct and keepPct), and the report states each value it
  used and where it came from. A value that is not a plain number in range is refused.
- The report's white logo (dark theme) draws at the size of the black one; it drew about twice as large. In print, a
  heading keeps with the table or cards after it, and table rows and cards are not split across pages.
- 8. Abstract, Destination makes one Abstract destination for each Data Collection Rule, as the solution template's
  createAbstractDestination does: the main rule's, named abstract.destinationName, and one for each family rule in the
  group, named <destinationName>-<family>. 1.2.1 made the main rule's only. A rerun updates them in place. Remove deletes
  only the destinations this tool made, by the ids it recorded (abstract.destinationId and abstract.familyDestinationIds),
  after checking each still has its name. Status lists every one.
- The destinations' default names are the template's: sentinel-<workspace>, and sentinel-<workspace>-<family> for each
  family rule (1.2.1's default was Microsoft Sentinel). A group set up with the portal form and then with this tool has one
  destination per rule: a destination found by its name is updated in place and recorded in abstract.adoptedDestinationIds,
  and remove keeps it. Remove deletes only the destinations this tool's own create returned. A name you give with
  --destination-name still wins; a settings file from 1.2.1 that holds Microsoft Sentinel keeps it only when this tool made a
  destination with it.
- Without read access to the Key Vault secret, the destination step no longer adds a client secret to the app on every
  run. It asks for the secret when it can ask; otherwise it makes a new one and, once every destination has taken it,
  removes the one this tool made before (recorded by key id in identity.clientSecretKeyId), so the app keeps one. A secret
  this tool did not make is never removed, and no secret is printed or logged.
- Internal notes are gone from the published files (comments in the module and the templates, and the assessment's
  empty-result texts, which now say "this workspace"). No behaviour changed.

## 1.2.1

- The assessment and comparison report's Phased plan says what to move first in words, for example "6 custom rules, 4
  hunting queries and 3 automation rules" and "No playbooks and 1 Microsoft-only rule stays", each with its Measured
  label. 1.2.0 printed the JSON of the counts there. assessment.json is unchanged.
- The report prints words where a value is empty: an empty-result control that could not run, a classic custom table
  with no plan or retention, and a source with no unparsed share. It printed None.

## 1.2.0

- The assessment and comparison report (9. Discovery, or `abstract-sentinel discovery compare`) works from a published
  install. The report's files (compare.py, the query runner, the source coverage table, the Microsoft facts and the logos)
  ship in the manifest and are checked by sha256 like every other file. It needs Python 3.9 or later, standard library
  only, and the Azure CLI with its log-analytics and resource-graph extensions. Without Python it says how to get it and
  still runs and saves the assessment queries. It writes assessment.html and assessment.json in a compare-<time> folder
  beside the other Discovery results.
- Installed versus the latest names the items that have an update (1.1.0 printed the array indexer instead), and the
  update command it suggests runs.
- Installed versus the latest reads a full-template deployment's content correctly: a plain deployment of the current
  solution template no longer shows its content as an older version.
- Installed versus the latest (menu V) and Remove items (menu Z) list the items by name: 1.1.0's menu V stopped with
  "Error formatting a string" after naming the array's indexer instead of the items.
- The report finds the Azure CLI by its path, so it runs where the CLI is az.cmd (Windows).
- 8. Abstract has the destination values sheet as a menu item (Destination values sheet), as well as the command
  `abstract-sentinel abstract fields`.
- The item texts say what the comparison report needs; nothing asks for a copy of a repository.
- Solution content 4.2.1 (see the solution's ReleaseNotes.md).

## 1.1.0

- Installs are pinned to a release tag and the manifest is checked against the release's manifest.json.sha256.
