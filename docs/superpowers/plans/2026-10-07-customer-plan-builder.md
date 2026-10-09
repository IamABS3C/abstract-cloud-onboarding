# Customer Plan Builder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff build one named, multi-cloud plan with a customer's non-secret values. The customer opens it from one link, with no sign-in, sees every command filled in, and ticks steps off.

**Architecture:** The plan is a small JSON document, base64url-encoded into the URL fragment of `/plan#…`, so nothing is stored or sent to a server. A placeholder vocabulary (`tools/guides/vocabulary/placeholders.yml`) defines every `<name>` the guides use. The template gate enforces it, and the catalog publishes it in `guides.json` so the builder knows which values each section needs. Two React pages: `/plans/new`, staff only, and `/plan`, public.

**Tech Stack:** Python 3 (tools/templates), React + TypeScript + Vite + vitest (app/web), the existing CDK/Amplify release.

**Spec:** `docs/superpowers/specs/2026-10-07-customer-plan-builder-design.md`

## Global Constraints

- Plans live only in the URL fragment after `#`. No new API route, table or storage. Progress ticks live in the customer's browser (localStorage).
- Never put an External ID, connection string, key file or API key in a plan, a link, `?a=`, localStorage or a `param_`. The app never holds an Abstract API key.
- `/plans/new` is staff only (added to `STAFF_PATHS`). `/plan` is public.
- Customer plans and the app's public pages show a "Preview" label while the templates live in the personal `IamABS3C` account.
- Every placeholder `<name>` in guide text must be defined in `tools/guides/vocabulary/placeholders.yml`; the gate fails otherwise.
- Copy rules: plain sentences, sentence-case headings, no jargon without a gloss, no emoji.
- One PR, gated by CI; `pnpm release` after merge.

## Review Focus

1. **A broken or truncated link** (a missing or invalid fragment, or an unknown version) must show "This plan link is incomplete" with a way to the public guides, never a blank page. Pinned in Task 2 and Task 4.
2. **A value containing `<`, `>`, `&` or quotes** (a customer name, a resource group) must render as text, never as HTML, and must not break the commands. Pinned in Task 2 (substitution) and Task 4 (React escapes).
3. **A guide that changed after the link was made**, so a section's saved answers no longer reach a plan, must say so for that section, not drop it silently. Pinned in Task 4.
4. **A placeholder with no value** must stay visible as `<name>` with its label, never as an empty string that turns a command into something else. Pinned in Task 2.
5. **Progress ticks from one plan must never show on another** customer's plan. They are keyed by the fragment's hash. Pinned in Task 4.

---

### Task 1: Placeholder vocabulary, gate, and publication

**Files:**
- Create: `tools/guides/vocabulary/placeholders.yml`
- Modify: `tools/templates/guides.py` (new `placeholder_problems`), `tools/templates/catalog.py` (publish the vocabulary in guides.json), `tools/templates/tests/test_guides.py`, `tools/templates/tests/test_catalog.py`

**Where the vocabulary lives:** in a subfolder, `tools/guides/vocabulary/`. `guides.load_all` globs `tools/guides/*.yml` and validates every match as a cloud guide, so a vocabulary file beside `aws.yml` would break the catalog and every generated page (PR #51 review). Add a test that `load_all` returns exactly `{"aws", "azure", "gcp"}`.

**Interfaces:**
- Produces: `guides.json` gains `"placeholders": {"<name>": {"label": str, "cloud": "aws"|"azure"|"gcp"|"any", "help": str, "secret": bool}}`. `guides.PLACEHOLDER = re.compile(r"<([a-z][a-z0-9-]*)>")`. `guides.placeholder_problems(guides_by_cloud, vocab) -> list[str]`.

- [ ] **Step 1: Inventory the placeholders the guides use now** (after the per-cloud lanes merged)

Run: `grep -rhoE "<[a-z][a-z0-9-]+>" tools/guides/*.yml | sort | uniq -c | sort -rn`
Expected: a list including `<your-stack-name>`, `<mg-id>`, `<subscription-id>`, `<logging-project-id>`, `<event-hub-resource-group>`, `<answers-file>`, `<region>`, `<ou-id>`, `<source>`, `<assignment-name>`, `<client-id>`, `<destination-resource-group>`.

- [ ] **Step 2: Write the failing test**

```python
# tools/templates/tests/test_guides.py
def test_every_placeholder_in_the_guides_is_defined():
    vocab = yaml.safe_load((REPO / "tools" / "guides" / "placeholders.yml").read_text())
    assert guides.placeholder_problems(guides.load_all(REPO / "tools" / "guides"), vocab) == []


def test_an_undefined_placeholder_is_named():
    g = copy.deepcopy(GOOD)
    g["plans"][0]["steps"][1]["commands"] = "deploy --project <made-up-thing>"
    problems = guides.placeholder_problems({"gcp": guides.validate(g)}, {})
    assert any("<made-up-thing>" in p for p in problems), problems


def test_a_secret_placeholder_is_flagged_as_secret():
    vocab = yaml.safe_load((REPO / "tools" / "guides" / "placeholders.yml").read_text())
    for name in ("external-id", "client-secret", "connection-string"):
        if name in vocab:
            assert vocab[name]["secret"] is True, name
```

- [ ] **Step 3: Run it to verify it fails**

Run: `.venv/bin/python -m pytest -q -p no:cacheprovider tools/templates/tests/test_guides.py -k placeholder`
Expected: FAIL (`placeholder_problems` does not exist; `placeholders.yml` is missing).

- [ ] **Step 4: Implement**

`tools/guides/vocabulary/placeholders.yml`: one entry for every name from Step 1, with this shape:

```yaml
mg-id: {label: "Management group ID", cloud: azure, secret: false,
        help: "az account management-group list --query \"[].name\" -o tsv"}
subscription-id: {label: "Subscription ID", cloud: azure, secret: false, help: "az account show --query id -o tsv"}
logging-project-id: {label: "Logging project ID", cloud: gcp, secret: false, help: "The project created or chosen in script step 3"}
your-stack-name: {label: "CloudFormation stack name", cloud: aws, secret: false, help: "The name you gave the stack when you launched it"}
answers-file: {label: "Answers file", cloud: gcp, secret: false, help: "The file you downloaded at the end of the guided setup"}
```

`guides.py`:

```python
PLACEHOLDER = re.compile(r"<([a-z][a-z0-9-]*)>")
_TEXT_FIELDS = ("do", "commands", "verify", "note", "warning")


def placeholder_problems(guides_by_cloud: dict[str, dict], vocab: dict) -> list[str]:
    """Every <name> a guide shows must be defined once, with a label and where to find it."""
    out = []
    for cloud, g in guides_by_cloud.items():
        steps = [*g.get("before", []), *g.get("after", []), *(s for p in g["plans"] for s in p["steps"])]
        for s in steps:
            for f in _TEXT_FIELDS:
                for name in PLACEHOLDER.findall(s.get(f, "") or ""):
                    if name not in vocab:
                        out.append(f"{cloud}: <{name}> in a step's {f} is not defined in tools/guides/vocabulary/placeholders.yml")
    return sorted(set(out))
```

`catalog.py`, where guides.json is written: load `tools/guides/vocabulary/placeholders.yml` when present, and add `"placeholders": vocab` to the JSON.

- [ ] **Step 5: Run the tests to verify they pass, plus the catalog test**

Run: `.venv/bin/python -m pytest -q -p no:cacheprovider tools/templates/tests/test_guides.py tools/templates/tests/test_catalog.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/guides/vocabulary/placeholders.yml tools/templates/guides.py tools/templates/catalog.py tools/templates/tests
git commit -m "Define every guide placeholder once and fail the gate on an undefined one."
```

### Task 2: The plan model: encode, decode, substitute, Launch Stack prefill

**Files:**
- Create: `app/web/src/customerPlan.ts`, `app/web/test/customerPlan.test.ts`
- Modify: `app/web/src/catalog.ts` (`launchStackUrl` takes optional params)

**Interfaces:**
- Consumes: `Guide`, `walk`, `planSteps` from `guides.ts`.
- Produces:
  - `interface Section { cloud: Cloud; answers: number[]; label?: string; values: Record<string, string> }`
  - `interface CustomerPlan { v: 1; customer: string; note?: string; sections: Section[] }`
  - `encodePlan(p: CustomerPlan): string`
  - `decodePlan(fragment: string): { plan: CustomerPlan } | { error: string }`
  - `fill(text: string, values: Record<string, string>): string`
  - `planHash(fragment: string): string`
  - `launchStackUrl(bucketUrl, key, region, id, params?: Record<string, string>)`, which drops any key matching `/externalid/i`.

- [ ] **Step 1: Write the failing tests**

```ts
// app/web/test/customerPlan.test.ts
import { expect, it } from 'vitest';
import { decodePlan, encodePlan, fill, planHash } from '../src/customerPlan';
import { launchStackUrl } from '../src/catalog';

const plan = { v: 1 as const, customer: 'Acme <Corp> & "Co"', sections: [
  { cloud: 'aws' as const, answers: [1, 0, 0, 0], label: 'Prod', values: { 'your-stack-name': 'acme-ct' } },
  { cloud: 'gcp' as const, answers: [1], values: { 'logging-project-id': 'acme-logs' } }] };

it('round-trips through the fragment', () => {
  expect(decodePlan(encodePlan(plan))).toEqual({ plan });
});

it('a broken, truncated or unknown link is an error, not a crash', () => {
  for (const bad of ['', 'not-base64!!', encodePlan(plan).slice(0, 10), btoa('{"v":2}')]) {
    expect('error' in decodePlan(bad)).toBe(true);
  }
});

it('fills known placeholders and leaves unknown ones visible', () => {
  expect(fill('aws cloudformation delete-stack --stack-name <your-stack-name> --region <region>', { 'your-stack-name': 'acme-ct' }))
    .toBe('aws cloudformation delete-stack --stack-name acme-ct --region <region>');
  expect(fill('x <a> y', { a: '' })).toBe('x <a> y');
});

it('progress keys differ per plan', () => {
  expect(planHash(encodePlan(plan))).not.toBe(planHash(encodePlan({ ...plan, customer: 'Other' })));
});

it('Launch Stack carries non-secret params and never an External ID', () => {
  const u = launchStackUrl('https://b.s3.amazonaws.com', 'k.yaml', 'eu-west-1', 'aws-source-x',
    { NamePrefix: 'acme', AbstractPrincipalArn: '027053844615', ExternalId: 'leak', externalid: 'leak' });
  expect(u).toContain('param_NamePrefix=acme');
  expect(u).toContain('param_AbstractPrincipalArn=027053844615');
  expect(u.toLowerCase()).not.toContain('externalid');
});
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd app/web && npx vitest run test/customerPlan.test.ts`
Expected: FAIL (the module does not exist).

- [ ] **Step 3: Implement `customerPlan.ts` and extend `launchStackUrl`**

```ts
// app/web/src/customerPlan.ts
// A customer plan lives entirely in the link, after the #: browsers never send that part to a server,
// so nothing is stored. Only non-secret identifiers belong here (spec: Secrets, never in the link).
import type { Cloud } from './catalog';

export interface Section { cloud: Cloud; answers: number[]; label?: string; values: Record<string, string> }
export interface CustomerPlan { v: 1; customer: string; note?: string; sections: Section[] }

const b64url = (s: string) => btoa(String.fromCharCode(...new TextEncoder().encode(s))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const unb64url = (s: string) => new TextDecoder().decode(Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0)));

export const encodePlan = (p: CustomerPlan) => b64url(JSON.stringify(p));

export function decodePlan(fragment: string): { plan: CustomerPlan } | { error: string } {
  try {
    const p = JSON.parse(unb64url(fragment.replace(/^#/, '')));
    const ok = p && p.v === 1 && typeof p.customer === 'string' && Array.isArray(p.sections)
      && p.sections.every((s: Section) => ['aws', 'azure', 'gcp'].includes(s.cloud) && Array.isArray(s.answers) && s.values && typeof s.values === 'object');
    return ok ? { plan: p as CustomerPlan } : { error: 'This plan link is incomplete or from a newer version.' };
  } catch {
    return { error: 'This plan link is incomplete. Ask whoever sent it for a new one.' };
  }
}

/** Replace <name> with the plan's value; a missing or empty value stays visible as <name>. */
export const fill = (text: string, values: Record<string, string>) =>
  text.replace(/<([a-z][a-z0-9-]*)>/g, (m, k: string) => (values[k] ? values[k]! : m));

/** A short, stable key for this exact link, so progress from one plan never shows on another. */
export function planHash(fragment: string): string {
  let h = 2166136261;
  for (const c of fragment) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); }
  return (h >>> 0).toString(36);
}
```

In `catalog.ts`, replace `launchStackUrl` with:

```ts
/** The CloudFormation console's create-stack page, preloaded with the public template copy and any
 *  non-secret parameter values. An External ID is never put in a URL, whatever the caller passes. */
export function launchStackUrl(bucketUrl: string, key: string, region: string, id: string, params: Record<string, string> = {}): string {
  const stackName = `abstract-${id.replace(/^aws-/, '')}`.slice(0, 120);
  const extra = Object.entries(params).filter(([k, v]) => v && !/externalid/i.test(k))
    .map(([k, v]) => `&param_${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('');
  return `https://${region}.console.aws.amazon.com/cloudformation/home?region=${region}#/stacks/create/review?templateURL=${encodeURIComponent(`${bucketUrl}/${key}`)}&stackName=${encodeURIComponent(stackName)}${extra}`;
}
```

- [ ] **Step 4: Run all web tests**

Run: `cd app/web && npx vitest run && npx tsc -p tsconfig.json`
Expected: PASS. The existing `launchStackUrl` test is unchanged, because params default to `{}`.

- [ ] **Step 5: Commit**

```bash
git add app/web/src/customerPlan.ts app/web/src/catalog.ts app/web/test/customerPlan.test.ts
git commit -m "Add the customer plan model: a link-only plan, placeholder filling, and Launch Stack prefill without an External ID."
```

### Task 3: The preview label

**Files:**
- Modify: `app/web/src/ui.tsx` (Header), `app/web/src/styles/app.css`, `app/web/test/header.test.ts` (or a new test)

- [ ] **Step 1: Write the failing test.** Render `<Header me={null} canSignIn={false} />` with the existing test setup in `app/web/test/header.test.ts`, and assert the text `Preview` is present with the title attribute "Templates are published from a personal GitHub account until they move to an Abstract-owned one."
- [ ] **Step 2: Run it.** `cd app/web && npx vitest run test/header.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `Header`, after the brand link: `<span className="chip" title="Templates are published from a personal GitHub account until they move to an Abstract-owned one.">Preview</span>`. Keep the 390 px header test passing.
- [ ] **Step 4: Run all web tests.** Expected: PASS.
- [ ] **Step 5: Commit** `Label the app Preview while the templates live in a personal account.`

### Task 4: The customer's plan page `/plan`

**Files:**
- Create: `app/web/src/pages/CustomerPlanPage.tsx`, `app/web/test/customerPlanPage.test.ts`
- Modify: `app/web/src/App.tsx` (route `/plan`), `app/web/src/styles/app.css` (print stylesheet)

**Interfaces:**
- Consumes: `decodePlan`, `fill`, `planHash`, `Section` (Task 2); `walk`, `planSteps`, `STAGES`, `stepTemplates`, `loadGuides` (guides.ts); `loadPublic`, `launchStackUrl` (catalog.ts); `config()`.
- Produces: `export function resolveSection(g: Guide, s: Section): { plan: Plan | null; problem?: string }`, exported for tests.

- [ ] **Step 1: Write the failing tests**

```ts
// app/web/test/customerPlanPage.test.ts
import { expect, it } from 'vitest';
import { resolveSection } from '../src/pages/CustomerPlanPage';
import type { Guide } from '../src/guides';
const g = { cloud: 'aws', title: 'Set up AWS', intro: 'i', start: 'q', questions: [{ id: 'q', ask: 'Where?', options: [{ label: 'S3', next: 'plan:p' }] }],
  plans: [{ id: 'p', title: 'Plan P', fits: 'f', why: 'w', steps: [] }] } as unknown as Guide;
it('resolves a section to its plan', () => { expect(resolveSection(g, { cloud: 'aws', answers: [0], values: {} }).plan?.id).toBe('p'); });
it('says so when the guide changed and the answers no longer reach a plan', () => {
  const r = resolveSection(g, { cloud: 'aws', answers: [5], values: {} });
  expect(r.plan).toBeNull(); expect(r.problem).toMatch(/changed since this link was made/);
});
```

- [ ] **Step 2: Run them.** `cd app/web && npx vitest run test/customerPlanPage.test.ts`. Expected: FAIL.

- [ ] **Step 3: Implement the page**

```tsx
// app/web/src/pages/CustomerPlanPage.tsx (core; layout follows Setup.tsx's StepCard and stage grouping)
export function resolveSection(g: Guide, s: Section): { plan: Plan | null; problem?: string } {
  const r = walk(g, s.answers);
  return r.plan ? { plan: r.plan } : { plan: null, problem: 'This part of the plan changed since this link was made. Ask for a new link.' };
}
```

The page component:
- Read `location.hash` and run `decodePlan`. On error, show a card with the message and a link to `/`.
- Load `loadGuides()` and `loadPublic()`.
- Header: `Onboarding plan for {plan.customer}`, the note, a "Preview" chip, "Print or save as PDF" (`window.print()`), and progress "N of M steps done".
- For each section: its heading is `cloudName(section.cloud)`, then `section.label`, then the plan title. Steps are grouped by stage, as on Setup.tsx. Every text field (`do`, `commands`, `verify`, `note`, `warning`) goes through `fill(text, section.values)`. Each step has a checkbox. The checkbox key is `plan-progress:${planHash(location.hash)}:${sectionIndex}:${stepIndex}` in localStorage, wrapped in try/catch.
- For each step template, render its card. AWS templates with `launch_stack_key` get a "Launch Stack" link from `launchStackUrl(config().launchBucketUrl, key, values['aws-region'] || 'us-east-1', id, { NamePrefix: values['name-prefix'], AbstractPrincipalArn: values['abstract-account'] })`.
- Never use `dangerouslySetInnerHTML`. Values render as React text.

Add `<Route path="/plan" element={<CustomerPlanPage />} />` in App.tsx. In app.css, add `@media print { .hdr, button, .no-print { display: none } .card { break-inside: avoid } }`.

- [ ] **Step 4: Run all web tests, typecheck and build.** Expected: PASS.

- [ ] **Step 5: Look at it.** Build, preview, and open a hand-made plan link with `npx tsx scripts/browse.ts http://localhost:<port>/plan#<encoded> out.png`. Check that the fragment is decoded, there are no page errors, the values are filled in, `<region>` is still visible when no value is given, and an invalid fragment shows the incomplete-link card.

- [ ] **Step 6: Commit** `Add the customer's plan page: one link, values filled in, steps to tick off, printable.`

### Task 5: The staff builder `/plans/new`

**Files:**
- Create: `app/web/src/pages/PlanBuilder.tsx`, `app/web/test/planBuilder.test.ts`
- Modify: `app/web/src/App.tsx`, `app/web/src/catalog.ts` (`STAFF_PATHS` adds `/plans/new`), `app/web/src/ui.tsx` (staff nav "Build a plan"), `app/web/src/guides.ts` (`GuidesFile.placeholders`)

**Interfaces:**
- Consumes: Task 1's `guides.json.placeholders`; `encodePlan` (Task 2); `walk`, `pathToPlan`, `planSteps` (guides.ts).
- Produces: `export function placeholdersFor(g: Guide, plan: Plan, vocab: Record<string, {label: string; secret: boolean}>): string[]`, the non-secret placeholder names a section's steps use, in order of first appearance.

- [ ] **Step 1: Write the failing tests**

```ts
// app/web/test/planBuilder.test.ts
import { expect, it } from 'vitest';
import { placeholdersFor } from '../src/pages/PlanBuilder';
import { needsSignIn } from '../src/catalog';
const step = (commands: string) => ({ stage: 'source', who: 'a', where: 'b', do: 'c', commands });
const g = { before: [step('x <mg-id>')], after: [step('y <external-id> <mg-id>')], plans: [] } as any;
const plan = { id: 'p', steps: [step('z <subscription-id>')] } as any;
const vocab = { 'mg-id': { label: 'MG', secret: false }, 'subscription-id': { label: 'Sub', secret: false }, 'external-id': { label: 'Ext', secret: true } };
it('asks only for the non-secret values a section uses', () => {
  expect(placeholdersFor(g, plan, vocab)).toEqual(['mg-id', 'subscription-id']);
});
it('the builder is staff only', () => { expect(needsSignIn('/plans/new')).toBe(true); expect(needsSignIn('/plan')).toBe(false); });
```

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement**
- `placeholdersFor`: scan `planSteps(g, plan)` text fields for `<name>`. Keep the names that are in the vocabulary with `secret: false`, deduplicated in order of first appearance. For an AWS section, also always append `aws-region`, `name-prefix` and `abstract-account` (the Launch Stack prefill values). Task 1 must define these three in `placeholders.yml` (`abstract-account`: "Abstract's AWS account for your tenant, shown on the integration page", `secret: false`). Add a test for the append.
- The page has a Customer name field (required) and a Note. "Add a section": choose a cloud, then answer that cloud's questions inline. Reuse the `walk` logic: render the current question's options as buttons, then show the resolved plan title with "Change". Add an optional section label, then inputs for `placeholdersFor(...)`, each showing the vocabulary `label` and `help`. Sections can be removed and repeated.
- "Preview" opens `/plan#${encodePlan(plan)}` in a new tab. "Copy customer link" copies `${location.origin}/plan#…`.
- Show the link length, and warn above 6,000 characters ("Split this into two plans").
- Add `STAFF_PATHS` `'/plans/new'`, the route, and the staff nav item "Build a plan".

- [ ] **Step 4: Run all web tests, typecheck and build.** Expected: PASS.

- [ ] **Step 5: Look at it.** You cannot sign in headlessly. Build and preview locally with `config.json` absent, so the staff gate shows "Staff pages are not available on this site". Check that. Then verify the builder by exercising `placeholdersFor` and `encodePlan` with the Acme example in a vitest test that builds the full Acme plan: AWS org CloudTrail, VPC Flow ×2 with two account IDs, Azure Entra, and a GCP folder. Decode it, and assert that every filled command for the sections with values has no `<placeholder>` left for the values given.

- [ ] **Step 6: Commit** `Add the staff plan builder: a named, multi-cloud plan with the customer's values, copied as one link.`

### Task 6: End to end, docs, release

**Files:**
- Modify: `app/infra/scripts/e2e.ts` (the deep-link check also opens `/plan#<valid>`; keep 17 checks), `docs/ROADMAP.md`, `README.md`, `docs/public/README.md` (one line on customer plans), `CLAUDE.md` (if a rule changed)

- [ ] **Step 1:** Extend the existing deep-link `expect` in `e2e.ts` to also fetch `${o.WebOrigin}/plan` and require the app shell. Keep the PASS count at 17; `e2e-floor.test.ts` must pass.
- [ ] **Step 2:** Run the full suites: `.venv/bin/python -m pytest -q -p no:cacheprovider tools`, then `pnpm -s typecheck && pnpm -s test && pnpm -s build`, then `python -m tools.templates generate --check`, then `LEAK_NAME_PATTERNS=canarycorp python -m tools.templates publish --out $TMPDIR/m`. Expected: all green.
- [ ] **Step 3:** Update ROADMAP Done (customer plan builder) and README (how staff build a plan).
- [ ] **Step 4:** Commit, push, open the PR, wait for CI, address review comments, then merge.
- [ ] **Step 5:** Run `pnpm release`. Then open a real plan link signed out on the live site with `scripts/browse.ts`, and check that the values are filled in and there are no page errors.
