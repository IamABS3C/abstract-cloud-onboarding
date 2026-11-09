# Cross-session contract — how parallel Claude sessions avoid building the same thing twice

**Written 2026-08-26 because the drift is already happening.**

---

## The evidence

A Notion search for "Model Forge" returns **two pages**:

| Page | ID | Created |
|---|---|---|
| Model Forge | `3c7d880f-e2a2-81fa-b138-e1c2fa110cb1` | 2026-08-25 |
| Model Forge | `3c8d880f-e2a2-8119-be1a-e3e0749f0b3b` | 2026-08-26 |

The newer one describes itself as *"THE existing master for Models/Fields/Operators/Processors/Functions"* — which means a session already noticed the collision and tried to resolve it **by creating another page**. That is the failure mode, not the fix.

Earlier the same audit found three copies of the same 7 CloudFormation templates, three copies of one Terraform module, and three generations of the same AWS onboarding toolkit. **This is not a hypothetical problem.**

## Why it happens

Every session starts with no knowledge of what the others built, and Notion's search is **title-only** — so a session looking for "the cloud onboarding database" will not find it unless it guesses the exact title. Creating a new page always *feels* safer than adopting someone else's.

## The rule

> **Before creating ANY Notion database, hub page, or top-level knowledge surface: read the registry. If a canonical surface exists for what you are about to build, extend it. Creating a parallel one requires a stated reason.**

The registry lives in two places that must agree:

1. **`generators/notion-registry.json`** in this repo — machine-readable, the source of truth for IDs.
2. **The Registry section of the Notion hub** — human-readable, so someone in a browser can find it.

## Registry format

```json
{
  "hub_page_id":     "3c8d880f-e2a2-813a-a9e0-ff8977af4a54",
  "database_id":     "fdf86a95-cc63-49a8-a9e5-83b5ec4a6dd0",
  "data_source_url": "collection://d297b868-c9ae-4bda-82bc-78555f414171",
  "views":   { "<name>": "view://..." },
  "formulas":{ "<name>": "formulaCode://..." },
  "nodes":   { "<node-id>": { "page_id": "...", "hash": "...", "synced": "YYYY-MM-DD" } }
}
```

`nodes` is the idempotency map. **Never sync without consulting it** — the hash decides create vs update vs skip, and without it a second run duplicates every page with no way back.

## Canonical surfaces, as of 2026-08-26

| Domain | Canonical | Owner | Do not create a parallel one |
|---|---|---|---|
| Cloud onboarding paths (AWS/Azure/GCP/OCI) | Database `fdf86a95-cc63-49a8-a9e5-83b5ec4a6dd0`, hub `3c8d880f-e2a2-813a-a9e0-ff8977af4a54` | this repo | Extend the database; add a row, not a page tree |
| AWS S3+SQS scenarios | The existing **AWS Log Ingestion hub** + **Scenario Library** `collection://76e6db8b-3bf8-4483-b0f4-7028f7721d99` | pre-existing | **Add a `Cloud` property to the Scenario Library** rather than forking it |
| Models / Fields / Operators / Processors | **Model Forge — UNRESOLVED, two pages exist.** See below | contested | **Do not create a third.** Resolve first |
| Field-engineering documents | `collection://2fdd880f-e2a2-80a0-ac9b-000baa44f967` | pre-existing | Add a row |
| Customer-facing docs tree | `21ed880f-e2a2-8046-a09e-e82855093a79` | pre-existing | This corpus *cites into* it; it does not replace it |

## The Model Forge collision — needs a human decision

Two pages, one day apart, both claiming the same domain. **A machine cannot safely pick.** What is needed:

1. Fetch both and diff their content.
2. Pick one as canonical — preferring the one with more inbound links, not the newer one.
3. Fold the other's unique content in, then **archive it with a pointer**, not delete it.
4. Record the survivor in the registry so no session recreates it.

Until that happens, **treat Model Forge as read-only** and do not write to either page. Two masters is worse than one stale master, because readers cannot tell which is authoritative.

## Checking in from another session

If you are a Claude session working on Abstract knowledge surfaces:

**Read first**
```bash
cat $HOME/Documents/GitHub/abstract-cloud-onboarding/generators/notion-registry.json
cat $HOME/Documents/GitHub/abstract-cloud-onboarding/docs/CROSS-SESSION-CONTRACT.md
```

**Then, before creating anything in Notion**
- Search Notion for the domain. Title-only search means try several phrasings.
- Check the canonical table above.
- If a surface exists → extend it. Add a database row or a property, not a new tree.
- If you genuinely need a new surface → create it, **then add it to the registry in the same change**. A surface not in the registry will be duplicated by the next session, and that is on the creator.

**Never**
- Create a second database for a domain that already has one.
- Hand-edit a page generated from a corpus. The next sync overwrites it, silently.
- Delete a duplicate. **Archive with a pointer** — you cannot know what links to it.
- Trust that "the newest page is the master." The Model Forge case is exactly that assumption failing.

## Extending the corpus rather than redesigning

The point of the corpus-then-generate shape is that **adding knowledge should be a data change, not a design exercise.**

To add a path: write one YAML file in `corpus/<cloud>/`, run the gate, run `--plan`, sync. The Notion page, its database row, its computed trust score and its position in every view all follow automatically.

To add a *property* every path should carry: one `ADD COLUMN` on the data source, one field in the corpus schema, one line in `properties()` in the generator. Every existing row picks it up on the next sync.

**What NOT to do:** build a second database because the first one's schema is not quite right. Alter the schema. That is why it is a database.

## Two hard constraints that shape all of this

**Notion API/MCP cannot do:** publish Sites, bind custom domains, share-to-web, invite guests, grant per-page permissions, create database or button automations, or create forms/template buttons. Those are **browser-only** — Playwright with an authenticated session, and a separate pass from any MCP work. Do not promise them as part of an MCP deliverable.

**CORRECTED 2026-08-26 — `chart` views ARE MCP-creatable.** This document previously listed "chart/dashboard layouts" as browser-only, inherited from a 2026-07 audit. An empirical test creating views of each type found `chart` succeeds via `notion-create-view`. `dashboard` remains unverified. The lesson is the one this file already argues for elsewhere: re-verify a capability claim rather than inheriting it, because "the API cannot do X" ages badly.

**Two more verified constructs, both non-obvious:**

- **`<database data-source-url=...>` CANNOT be authored in markdown.** It returns `400 Data source not found`. The only working way to put a live database view on a page is `notion-create-view` with `parent_page_id`, which appends an inline linked-view block. To place it inside a tab: create it, `fetch` the page to read back the block id, then `update-page` to move the tag. **The filter, sort and column set survive the move.**
- **A `<page>` tag on a database ROW would rip it out of the database** and orphan the sync registry. The 7 path pages are rows, not subpages. Never reference them with `<page>`; use `<mention-page>`.

**Rate limit is ~3 req/s** with no paid raise, and search is **title-only**. So: throttle, keep an idempotent id map, and maintain your own index — do not rely on being able to find things by content later.

## Formula gotcha, recorded so nobody loses an hour to it

Notion formula 2.0 rejected `join(sep, [list])` with a bare `Type error with formula` and **no indication of which of four batched `ADD COLUMN` statements failed** — so all four were rejected together. Add formulas **one at a time** to find the working construct, then batch. String concatenation with `+` works where `join()` did not.

Formula columns also come back as `formulaResult://` references over the API rather than values. They resolve in the UI. That is not a failure.
