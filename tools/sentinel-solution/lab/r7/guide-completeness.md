# Guide completeness

The setup walkthrough (docs/public/sentinel-walkthrough) and the Discovery guide (docs/public/sentinel-discovery), read step by step as a customer against the code at 6d6ee008, on 2026-12-08. Every picture (90 and 15) was looked at, both pages at 1280 and 1440 wide, the Export PDF panel, and the opening pages of three ready-made PDFs; every page of every PDF is looked at after the reprint.

| Severity | Items |
|---|---|
| Stops the reader | 5 |
| Wrong | 19 |
| Missing | 18 |
| Unclear | 9 |
| Picture | 9 |
| PDF | 3 |

Status on 2026-12-08, branch sentinel-guides-complete: 63 fixed, 0 open. Installer text and pictures are for abstract-sentinel 1.2.0.
| Total | 63 |

## Stops the reader

| Guide | Section | Issue | Evidence | Fix | Status |
|---|---|---|---|---|---|
| Both | Installer start | The one-line start stops with 404. install.sh and install.ps1 read the files of the tag abstract-sentinel-v1.1.0 and check them against that release; the public repository has neither. | templates/azure/_cli/abstract-sentinel/install.sh:35; public install.sh run in a temp HOME on 2026-12-08: "Invoke-RestMethod: 404: Not Found"; 0 releases on absec-destinations | Publish the release with tools/sentinel-solution/cli/release_cli.py --publish. Not a guide change | Fixed: release abstract-sentinel-v1.1.0 published; the start works |
| Walkthrough | By hand: rules, workbooks, connector tile, playbooks | Four steps print blocks that use $RG, $WS, $ARM, $DL and fill, but the method never shows the settings block that defines them. | tools/sentinel_walkthrough/model.py:1005 (manual-portal "before" has clicks and no block); page: steps 14, 16, 17 and 19 | Show the settings block in this method before the steps that need it | Fixed |
| Walkthrough | By hand: the same four steps | The action says "Run the Azure CLI or PowerShell tab". There is no tab in this method. | tools/sentinel_guides/manual.py:497, 518, 570; tools/sentinel_playbook/manual_steps.py (Data connector line) | Say to run the block below in Cloud Shell (Bash) | Fixed |
| Walkthrough | Installer: register the app | The step prints blocks that use $AppName, $Kv, $APP_NAME and $KV, which the installer method never sets. The installer does this itself (section 3, Identity). | model.py:1106 (menu-* use the by-hand blocks); cli/src manifest items app, keyvault | Use the installer: 3. Identity, Entra app registration for Abstract, Create | Fixed |
| Walkthrough | Installer: settings values | "Choose 8, Abstract, then Status" does not write the values file. The command abstract-sentinel abstract fields does. | model.py abstract-settings menu variant; cli/src/90-cli.ps1:393 (fields calls Export-AbsDestinationSheet; status does not) | Give the command, with what it writes | Fixed |

## Wrong

| Guide | Section | Issue | Evidence | Fix | Status |
|---|---|---|---|---|---|
| Walkthrough | Form: fields to set | Fallback table is listed as "On". The field is a list: When no other table takes the event, Always, Off. | page.py form_rows; createUiDefinition.json fallback control; page text "Fallback table (AbstractEventLogs_CL) On" | Print the option the reader picks | Fixed |
| Walkthrough | Form: more detail | Tells the reader to tick "Store each event once", a box the form no longer has. | tools/sentinel_guides/arm.py s5 list item 3; createUiDefinition.json has "Fallback table (AbstractEventLogs_CL)" instead | Rewrite for the Fallback table list | Fixed |
| Walkthrough | New workspace | The heading says "deploy, then redeploy once"; the text under it says one run is enough. The scenario says to redeploy. | page.py:1138; page_text.py:199 against page_text.py FIRST_DEPLOY and the table wait in main.bicep | One message: one run; what to do if it stops | Fixed |
| Walkthrough | Content tab: API connector | Says the connector creates a Data Collection Rule and an endpoint. It creates four tables; Connect makes the rule and endpoint. | tools/sentinel-solution/form/help_text.py:719; lab/r7/api-connector-trim-proof.md | Correct the help text at its source, and the guide follows | Fixed |
| Walkthrough | Key Vault step (form, by hand, code) | Says the playbooks read the API key from Key Vault when they run. The key is on each playbook's Abstract connection, set by the deployment. | model.py keyvault why; help_text.py (playbooks never read the secret); page_text.py ROLES | Correct the reason and the role text | Fixed |
| Walkthrough | Installer: main menu | Says the menu lists sections 1 to 9. Settings is S, so the menu shows 1 and 3 to 9. | cli/src/90-cli.ps1 Show-AbsMenu; model.py menu-get | List the menu as it is | Fixed |
| Walkthrough | Installer: deploy | Menu names do not exist: "the full deployment", "Install". The menu says Everything in one deployment, then Create (install, after a preview). | manifest.json item solution; 90-cli.ps1 Show-AbsItemMenu; model.py menu_items | Use the menu's own names | Fixed |
| Walkthrough | Installer: settings | Describes a list of questions. Settings is a list of 16 values you pick from, with S to open it and W to save. | 90-cli.ps1 Show-AbsSettingsMenu | Rewrite as pick, change, save | Fixed |
| Walkthrough | Label automation rule | Says Order 1. The template installs it at 900 and up, after the reader's own rules. | manual.py:547; items.json automationRules order; content ReleaseNotes 4.2.0 | Order 900 | Fixed |
| Walkthrough | File names | 12 file links print a name that is not the file's name ("all-vendor table routes.template.json"). | page.py quick_terms and customer_words rewrite link text; counted from index.html | Keep file names out of the word swaps | Fixed |
| Walkthrough | Where the destination shows in Abstract | Two tab names for the same place: Enabled and Configured. | model.py abstract-destination done_when (Enabled); help_text.py and template_does (Configured) | One wording that holds for both | Fixed |
| Walkthrough | Playbook automation role | The role table and a picture say the form refuses to deploy without the role. The form now skips the two rules and says so, and can grant the role. | page_text.py ROLES; block-automation-role.webp; help_text.py; ReleaseNotes 4.2.0 | Rewrite, replace the picture | Fixed |
| Walkthrough | Parser | "the Abstract workbook" reads the parser. There are four workbooks; two read it. | page_text.py PARSER, SCENARIOS own-content and edited | Name Operations and Detection & Response | Fixed |
| Walkthrough | Next links | A step's Next link names a title the reader's step does not have (form: "Write the Abstract settings file", by hand: "Lane family rules"). | page.py next_of uses the raw title, step_title another | One title function for heading, rail and Next | Fixed |
| Discovery | Form: more detail | Names a setting "Every setting". The form says Show every setting. | tools/sentinel_discovery_page/page.py step_form_deploy; createUiDefinition.json | Use the label | Fixed |
| Discovery | Form: workspace | "switch How to choose the workspace to enter it yourself". The choice is Another subscription, with three lists. | createUiDefinition.json Workspace tab | Use the labels | Fixed |
| Discovery | Installer: inventory, workbook, removal | "Install" and "Remove" are not in the menu. It says Create (install, after a preview) and Delete; an action item says Run. | 90-cli.ps1 Show-AbsItemMenu | Use the menu's own names | Fixed |
| Discovery | Installer: run in Azure | Run time 10 to 30 minutes in one place, 5 to 15 in another, for the same template. | discovery page.py step_inst_inventory against step_form_deploy and ref_cost | Give one range from the template | Fixed |
| Discovery | Outputs | Says readErrors is 0. The portal shows an empty box for a 0 in this output. | discovery shots/deploy-outputs.webp | Say 0 or empty | Fixed |

## Missing

| Guide | Section | Issue | Evidence | Fix | Status |
|---|---|---|---|---|---|
| Walkthrough | API connector | No step connects it: Add Abstract account, vendor account id, API key, optional base URL, what Connect makes, when rows arrive. | tools/sentinel-ccf/api_connector.py:311-322; lab/r7/api-connector-connect-followup.md | New step in every method, with the empty pane as a picture | Fixed |
| Walkthrough | Turning on the content | The form, installer and code methods end without turning on a rule, opening a workbook or running a playbook. | flow of the three methods; no step after abstract-route | New steps: rules, workbooks, playbooks | Fixed |
| Walkthrough | Tune at source scope | Nothing says which incidents Tune at source acts on, or that the filter must be attached to a rule in Abstract. | test_tune_scope_r7.py; items.json Abstract-Tune-At-Source | Say it in the playbook step | Fixed |
| Walkthrough | Defender option | abstract-sentinel diagnose --defender is not in the guide. | cli/src/75-discovery.ps1:359-406; 90-cli.ps1:30 | Add it to Diagnose with the two read permissions and consent | Fixed |
| Walkthrough | Update and uninstall | No place says how to update or uninstall, or what each keeps. | 90-cli.ps1 help (update, versions, remove, uninstall); 50-templates.ps1 Remove-AbsStacks | New Reference section and installer step | Fixed |
| Walkthrough | Failed deployment | Nothing tells a portal reader to open the failed deployment and deploy again. | template README Prerequisites (InvalidOutputTable, Redeploy) | Add to When something stops and to the deploy step | Fixed |
| Walkthrough | Form: trust prompt | The prompt is in a closed section. The numbered steps of the form do not mention it. | page.py arm-form; model.py template-deploy clicks | Put it in the steps, with its picture | Fixed |
| Walkthrough | Form: numbered steps | One action covers nine tabs. No picture shows on the step. | model.py template-deploy clicks | One action per tab with its picture | Fixed |
| Walkthrough | Pictures on the steps | Every picture is two clicks away, in More detail then Screenshots. | page.py step_more; pages seen at 1280 and 1440 | Show the pictures a step needs on the step | Fixed |
| Walkthrough | What gets installed tab | Printed as an empty table with 0 fields, and no picture. | page.py form_tabs; page text | Describe it, with a picture | Fixed |
| Walkthrough | ASIM and Content tabs | No picture. | page.py FORM_SHOTS | Take both | Fixed |
| Walkthrough | Installer: destination, hub solutions, keys | The installer creates the destination and installs the Content hub solutions. The guide sends the reader to two portals. | manifest.json items destination, hub-*, abstract-key | Give the installer way, with the by-hand way in detail | Fixed |
| Walkthrough | Workbooks: Source coverage | The picture of Discovery & Assessment has no Source coverage tab. | r5-wb-assessment-scorecard.webp; workbook-assessment.json | New pictures | Fixed |
| Discovery | Source coverage | One vague sentence ("When the report has a Source coverage section"). No step, picture or explanation. | discovery page.py step_inst_assessment; PR 104 | New step for both methods: the workbook tab, what each column means, the report section | Fixed |
| Discovery | Comparison report for a customer | The report needs a copy of this repository, which is private; compare.py is not published. | 75-discovery.ps1 Get-AbsCompareScript; public file list has no compare.py | Say who has it; give the reader Source coverage without it | Fixed for installer 1.2.0: menu 9 item 3 or discovery compare, abstract-sentinel-discovery/compare-<time>/assessment.html and .json, Python 3.9, run times measured over five runs of the 1.2.0 build (compare 103 to 535 s, assessment 135 to 248 s); a missing az extension does not stop the report; picture installer-compare added |
| Discovery | Form: Run tab, What to read choices, trust prompt picture | The Run tab and the two KQL switches are not in the steps. | createUiDefinition.json | Add them | Fixed |
| Discovery | When something stops | Discovery has no troubleshooting. | discovery page.py reference groups | New section from the template's own messages | Fixed |
| Discovery | Defender option | Not in the guide. | as above | Point to Diagnose | Fixed |

## Unclear

| Guide | Section | Issue | Evidence | Fix | Status |
|---|---|---|---|---|---|
| Both | Wording swaps | A filter replaces "only", "first" and "best" word by word: "is the just role", "Its just data actions", "reads Azure just", "Single tenant alone", "read-access inventory", "to begin, see what it would remove". 171 sentences change, 400 times. | page.py:1774 PLAIN_WORDS; counted by logging every swap on both pages | Rewrite the sentences, and make the build refuse the bad patterns | Fixed |
| Walkthrough | Lead-ins with nothing after them | 7 lines end with a colon and the block they announce is missing, among them the list of menu sections. | page.py safe_blocks drops pre and refused lists; counted from index.html | Drop the line with its block; keep the menu list | Fixed |
| Walkthrough | Click paths | 40 or more sentences are drawn as a click path ("Secrets lists abstract-api-key", "Application" cut from "(client) ID"). | model.py PATH_RX and split_path; listed from index.html | End a path at its last name | Fixed |
| Walkthrough | Setup files text | The installer and form readers are told about by-hand vendor folders. | page.py files_home | Show it where files are used | Fixed |
| Walkthrough | Notes for other methods | "use the Portal tab", "For the template routes", "the by-hand script", "from the same run" appear where they do not apply. | manual.py app, destination notes | Remove or scope | Fixed |
| Walkthrough | Test and internal narrative | "55 to 60 minutes when we checked", "A playbook run on a test incident", "cited in the facts file", "not public in this repository", "compare.py, run from a repository checkout". | page_text.py:321; model.py:1628; workbook guidance in page.py workbook_tabs | Plain statements | Fixed |
| Walkthrough | What the template creates | 17 rows say "Part of this module." or "from seed". | page.py resource_groups, nice_name | Say what each is | Fixed |
| Walkthrough | Storage table | The same paragraph is printed four times for the four table plans. | model.py ingestion_modes | One row | Fixed |
| Both | Reference: singular | "1 workbooks", "1 files". | page.py expander meta | Singular | Fixed |

## Picture

| Guide | Section | Issue | Evidence | Fix | Status |
|---|---|---|---|---|---|
| Walkthrough | r5-playbook-run-history, r5-wb-detection-abstract-side | Lab group and workspace names are readable (abs-r5-...). The check did not look for them. | OCR; lab/r4/shots_old_names.py LAB pattern has abs-r4 alone | Replace both; widen the check | Fixed in PR 114 |
| Walkthrough | ws-done, dcr-deploy-done, iam-done | An id is readable in part. | OCR and by eye | Mask | Fixed in PR 114 |
| Walkthrough | contenthub-abstract | Version 4.1.2 and one workbook. | by eye; content is 4.2.0 with four | Retake | Fixed |
| Walkthrough | form-basics, form-app-destination, form-playbooks, block-* (3) | Taken from an older form: no What gets installed tab, older text, filled secret boxes. | by eye | Retake from the published form with empty boxes; drop block-automation-role | Fixed: form pictures retaken on the 1.1.0 form with empty secret boxes; block-family-only and block-dce-region checked against the same form and kept |
| Walkthrough | deploy-outputs, template-editor, ms-deploy-params | Older template (contentTemplateCount 17, 61 parameters), and deploy-outputs has its file name as caption. | by eye; arm.py:691 | Retake deploy-outputs; drop the two from the form method | Fixed |
| Walkthrough | Installer pictures (8) | Rows were cut to hide names, so menu rows 4 and settings rows 1, 4 and V are missing, and the banner is squashed. | by eye | Retake in a terminal with example names | Fixed: installer pictures retaken whole from 1.1.0 with names masked, no rows cut. Retaken from the served 1.2.0: banner, menu 8 (new), Versions (new), run report |
| Walkthrough | App pictures (7) | Two app names, neither set matching the step in full. | by eye | Keep one set | Fixed: app-register and app-overview now show abstract-sentinel-destination (the name repainted, as the app no longer exists in the lab); installer-app retaken |
| Discovery | Installer pictures (8) | Same cuts. Small text. The report pictures show a header and no content. | by eye | Retake | Fixed: Discovery installer pictures retaken whole from 1.1.0. Retaken from the served 1.2.0: banner and the compare item |
| Discovery | ps-52, ps-54, bash-02, bash-04, bash-05 | Dropped earlier. ps-52 and bash-02 repeat pictures the guide has. The report list (ps-54, bash-05) leaves Reports without a picture. | aco-guides-work/r6 | One picture of the report; no need for the rest | Fixed |

## PDF

| Guide | Section | Issue | Evidence | Fix | Status |
|---|---|---|---|---|---|
| Walkthrough | Form PDF | 195 pages: each field of the form prints on its own page, in four narrow columns. | PDF seen page by page; printbook.css tr break-inside: avoid | Print field tables as blocks that flow | Fixed: field tables print in 9 pt and rows flow across pages; the form PDF is 117 pages |
| Both | All PDFs | A heading can end a page with its picture on the next; large blank areas. | PDFs seen; printbook.css | Smaller pictures, keep headings with content | Fixed: headings and More detail keep with what follows; pictures never split. Some section ends still leave white space where a new section starts a page |
| Walkthrough | Tables on the page at 1280 | Narrow columns break words ("workspac e", "CommonSecurityLo g"). | seen at 1280 and 1440 | Column widths | Fixed |
