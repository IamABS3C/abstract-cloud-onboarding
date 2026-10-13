// The step-by-step guide, as `python -m tools.templates catalog` writes it from tools/guides/steps/<cloud>.yml, with
// the roles from tools/gcp-guided-setup/permissions.json attached. The same data renders docs/<cloud>/STEP-BY-STEP.md.
import type { Cloud } from './catalog';

export type PathId = 'console' | 'cli' | 'infra';
export type When = Record<string, string | string[]>;
export interface Item {
  say?: string; run?: string; paste?: string; note?: string; warn?: string; shot?: string; alt?: string; open?: string; label?: string;
  when?: When;
}
export interface Choice { id: string; ask: string; options: { id: string; label: string; help: string }[] }
export interface Value { key: string; label: string; help?: string; example: string; pattern: string; when?: When }
export interface Role {
  set: 'setup' | 'infra-manager' | 'infra-manager-sa'; kind: 'scope' | 'project' | 'billing' | 'service_account';
  scopes?: string[]; role: string; title: string; need: 'required' | 'optional'; why: string; steps: number[]; permissions: string[];
}
export interface WalkStep {
  id: string; title: string; script_step?: number; lede: string; when?: When; optional?: boolean;
  console?: Item[]; cli?: Item[]; infra?: Item[]; template?: string | Record<string, string>; check?: string;
  trouble?: { if: string; then: string }[]; docs: { title: string; url: string }[]; roles: Role[];
}
export interface StepGuide {
  cloud: Cloud; title: string; intro: string; choices: Choice[]; values: Value[]; steps: WalkStep[];
  role_sets: Record<string, { title: string; for: string; member: string }>;
  bind: Record<string, string>; members: Record<string, string>;
}
export interface StepsFile { version: 1; guides: Partial<Record<Cloud, StepGuide>> }
export interface Answers { path: PathId; scope: string; project: string; audit: string; [choice: string]: string }

/** The first option of every choice, for whatever the link leaves out. */
export function answersFrom(g: StepGuide, q: URLSearchParams): Answers {
  return Object.fromEntries(g.choices.map((c) => {
    const v = q.get(c.id);
    return [c.id, v && c.options.some((o) => o.id === v) ? v : c.options[0]?.id ?? ''];
  })) as Answers;
}

export const matches = (when: When | undefined, a: Answers) =>
  !when || Object.entries(when).every(([k, v]) => (Array.isArray(v) ? v : [v]).includes(a[k] ?? ''));

/** What a step says on a path: its own list, or for Infrastructure Manager the command line's. */
export const pathItems = (s: WalkStep, path: PathId): Item[] =>
  (s[path] ?? (path === 'infra' ? s.cli : undefined) ?? []);

/** The steps shown for these answers, each with only the items that apply. */
export function visibleSteps(g: StepGuide, a: Answers): { step: WalkStep; items: Item[] }[] {
  const path = a.path as PathId;
  return g.steps.filter((s) => matches(s.when, a))
    .map((step) => ({ step, items: pathItems(step, path).filter((it) => matches(it.when, a)) }))
    .filter((x) => x.items.length > 0);
}

/** The roles a step shows for these answers: the scope's own row where a role differs by scope. */
export const visibleRoles = (s: WalkStep, a: Answers): Role[] =>
  s.roles.filter((r) => !r.scopes || r.scopes.includes(a.scope));

export const PLACEHOLDER = /\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b/g;
const CONSTANTS = new Set(['ADMIN_READ', 'DATA_READ', 'DATA_WRITE']);

/** Text with every placeholder that has a value filled in. The rest stay as they are. */
export function fill(text: string, values: Record<string, string>): string {
  return text.replace(PLACEHOLDER, (k) => (CONSTANTS.has(k) ? k : values[k]?.trim() || k));
}

/** Text split into plain runs and placeholders still unfilled, so a page can mark what is left to type. */
export function parts(text: string, values: Record<string, string>): { text: string; open: boolean }[] {
  const out: { text: string; open: boolean }[] = [];
  let last = 0;
  for (const m of text.matchAll(PLACEHOLDER)) {
    const k = m[0];
    const v = CONSTANTS.has(k) ? k : values[k]?.trim();
    out.push({ text: text.slice(last, m.index), open: false }, v ? { text: v, open: false } : { text: k, open: true });
    last = m.index! + k.length;
  }
  out.push({ text: text.slice(last), open: false });
  return out.filter((p) => p.text);
}

/** The one command that grants a role, for these answers. Matches what abstract-gcp-setup.sh --grant prints. */
export function grantCommand(g: StepGuide, r: Role, a: Answers): string {
  const key: string = r.kind === 'scope' ? (a.scope === 'project' ? 'project-scope' : a.scope) : r.kind;
  return (g.bind[key] ?? '').replace('MEMBER', g.members[r.set] ?? '').replace('ROLE', r.role);
}

/** Where a role goes, in words. */
export function roleWhere(r: Role, a: Answers): string {
  switch (r.kind) {
    case 'scope': return a.scope === 'organization' ? 'the organization' : a.scope === 'folder' ? 'the folder' : 'the project the logs come from';
    case 'project': return 'the logging project';
    case 'billing': return 'the billing account';
    default: return 'the Infrastructure Manager service account';
  }
}

/** A value is valid when it is empty (not typed yet) or matches its pattern. */
export const valid = (v: Value, text: string) => !text.trim() || new RegExp(v.pattern).test(text.trim());

/** Only the values that match their pattern go into a command: anything else stays a marked placeholder, so a typo
 *  or pasted shell syntax never reaches a command someone copies. */
export const usable = (vs: Value[], typed: Record<string, string>): Record<string, string> =>
  Object.fromEntries(vs.filter((v) => typed[v.key]?.trim() && valid(v, typed[v.key] ?? '')).map((v) => [v.key, typed[v.key]!.trim()]));

/** The Terraform template for the chosen scope. */
export const templateFor = (s: WalkStep, a: Answers): string | undefined =>
  typeof s.template === 'string' ? s.template : s.template?.[a.scope];

export const stepsLink = (cloud: Cloud, a?: Answers) =>
  `/setup/${cloud}/steps${a ? `?${new URLSearchParams(a).toString()}` : ''}`;

let cache: Promise<StepsFile> | null = null;
export const loadSteps = () => (cache ??= fetch('/catalog/steps.json', { cache: 'no-cache' })
  .then((r) => { if (!r.ok) throw new Error(`The step-by-step guide did not load (HTTP ${r.status}).`); return r.json() as Promise<StepsFile>; })
  .catch((e) => { cache = null; throw e; }));
