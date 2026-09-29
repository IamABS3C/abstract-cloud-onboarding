// Pure rules for bundles: input validation, the review state machine and verify parsing.
// No AWS here, so every rule is unit-tested (test/rules.test.ts).

export type Status = 'draft' | 'review_pending' | 'changes_requested' | 'approved' | 'deployed';
export type Action = 'submit' | 'approve' | 'request_changes' | 'mark_deployed' | 'reopen';

export interface Caller { email: string; groups: string[] }

export interface CatalogParam { name: string; secret?: boolean; allowed?: unknown[] | null }
export interface CatalogFormat { kind: string; recommended?: boolean; parameters?: CatalogParam[]; files?: string[] }
export interface CatalogEntry { id: string; cloud: string; title: string; formats: CatalogFormat[]; depends_on_files?: string[] }
export interface Catalog { entries: CatalogEntry[]; files: Record<string, { size: number; sha256: string }> }

export type ParamValue = string | number | boolean;
export interface BundleItem { entryId: string; formatKind: string; params: Record<string, ParamValue> }
export interface Target { resourceGroup?: string; location?: string; managementGroupId?: string; awsRegion?: string; stackPrefix?: string }
export interface BundleInput { name: string; workspace: string; cloud: string; items: BundleItem[]; target: Target }

export class RuleError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

const NAME = /^[\p{L}\p{N} .,:()'’\-–—/&+]{1,120}$/u;
const WORKSPACE = /^[a-z0-9][a-z0-9-]{0,62}$/;
const KEY = /^[A-Za-z_][A-Za-z0-9_-]{0,80}$/;
const TARGET: Record<keyof Target, RegExp> = {
  resourceGroup: /^[\w.()-]{1,90}$/,
  location: /^[a-z0-9]{2,40}$/,
  managementGroupId: /^[\w.()-]{1,90}$/,
  awsRegion: /^[a-z]{2}-[a-z]+-\d$/,
  stackPrefix: /^[A-Za-z][A-Za-z0-9-]{0,40}$/,
};

/** Where the bundle deploys. Every field is optional and, when given, must look like the real thing. */
export function validateTarget(raw: unknown): Target {
  if (raw === undefined || raw === null) return {};
  if (typeof raw !== 'object' || Array.isArray(raw)) throw new RuleError(400, 'target must be an object.');
  const out: Target = {};
  for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
    const re = TARGET[k as keyof Target];
    if (!re) throw new RuleError(400, `target.${k} is not a known field.`);
    if (v === '' || v === null || v === undefined) continue;
    if (typeof v !== 'string' || !re.test(v)) throw new RuleError(400, `target.${k} is not valid.`);
    out[k as keyof Target] = v;
  }
  return out;
}

/** Validate a bundle against the catalog. Secret parameters are refused: they never pass through the app. */
export function validateBundle(input: unknown, catalog: Catalog): BundleInput {
  if (!input || typeof input !== 'object') throw new RuleError(400, 'Body must be a JSON object.');
  const b = input as Record<string, unknown>;
  const name = String(b.name ?? '').trim();
  if (!NAME.test(name)) throw new RuleError(400, 'Name is required: up to 120 letters, numbers and punctuation.');
  const workspace = String(b.workspace ?? '').trim();
  if (!WORKSPACE.test(workspace)) throw new RuleError(400, 'Workspace must be lower case letters, numbers and hyphens.');
  const cloud = String(b.cloud ?? '');
  if (!['aws', 'azure', 'gcp'].includes(cloud)) throw new RuleError(400, 'Cloud must be aws, azure or gcp.');
  if (!Array.isArray(b.items) || b.items.length === 0 || b.items.length > 20) throw new RuleError(400, 'A bundle holds 1 to 20 templates.');
  const byId = new Map(catalog.entries.map((e) => [e.id, e]));
  const seen = new Set<string>();
  const items: BundleItem[] = b.items.map((raw, i) => {
    const it = (raw ?? {}) as Record<string, unknown>;
    const entry = byId.get(String(it.entryId ?? ''));
    if (!entry) throw new RuleError(400, `Item ${i + 1}: unknown template.`);
    if (entry.cloud !== cloud) throw new RuleError(400, `Item ${i + 1}: ${entry.title} is not a ${cloud} template.`);
    if (seen.has(entry.id)) throw new RuleError(400, `Item ${i + 1}: ${entry.title} is already in the bundle.`);
    seen.add(entry.id);
    const fmt = entry.formats.find((f) => f.kind === it.formatKind) ?? null;
    if (!fmt) throw new RuleError(400, `Item ${i + 1}: ${entry.title} has no ${String(it.formatKind)} format.`);
    const declared = new Map((fmt.parameters ?? []).map((p) => [p.name, p]));
    const params: Record<string, ParamValue> = {};
    const rawParams = (it.params ?? {}) as Record<string, unknown>;
    if (typeof rawParams !== 'object' || Array.isArray(rawParams)) throw new RuleError(400, `Item ${i + 1}: params must be an object.`);
    for (const [k, v] of Object.entries(rawParams)) {
      if (!KEY.test(k)) throw new RuleError(400, `Item ${i + 1}: parameter name ${k} is not valid.`);
      const p = declared.get(k);
      if (!p) throw new RuleError(400, `Item ${i + 1}: ${k} is not a parameter of this template.`);
      if (p.secret) throw new RuleError(400, `${k} is a secret. Secrets are set at deploy time and never entered here.`);
      if (v === '' || v === null || v === undefined) continue;
      if (!['string', 'number', 'boolean'].includes(typeof v)) throw new RuleError(400, `Item ${i + 1}: ${k} must be text, a number or true/false.`);
      if (typeof v === 'string' && v.length > 2000) throw new RuleError(400, `Item ${i + 1}: ${k} is too long.`);
      if (p.allowed && p.allowed.length && !p.allowed.some((a) => String(a) === String(v))) throw new RuleError(400, `Item ${i + 1}: ${k} must be one of ${p.allowed.join(', ')}.`);
      params[k] = v as ParamValue;
    }
    return { entryId: entry.id, formatKind: fmt.kind, params };
  });
  return { name, workspace, cloud, items, target: validateTarget(b.target) };
}

/** Who may record what happened after approval: the author, DevOps or an admin. */
export const canOperate = (c: Caller, createdBy: string) => c.email === createdBy || c.groups.includes('devops') || c.groups.includes('admin');
const isSecurity = (c: Caller) => c.groups.includes('security') || c.groups.includes('admin');

/** The next status for an action, or a RuleError saying why it is not allowed. */
export function transition(status: Status, action: Action, caller: Caller, createdBy: string): Status {
  const own = caller.email === createdBy;
  switch (action) {
    case 'submit':
      if (status !== 'draft' && status !== 'changes_requested') break;
      if (!own && !caller.groups.includes('admin')) throw new RuleError(403, 'Only the person who built the bundle can send it for review.');
      return 'review_pending';
    case 'approve':
    case 'request_changes':
      if (status !== 'review_pending') break;
      if (!isSecurity(caller)) throw new RuleError(403, 'Only a security reviewer can review a bundle.');
      if (own) throw new RuleError(403, 'A bundle is reviewed by someone other than the person who built it.');
      return action === 'approve' ? 'approved' : 'changes_requested';
    case 'mark_deployed':
      if (status !== 'approved') break;
      if (!canOperate(caller, createdBy)) throw new RuleError(403, 'Only its author, DevOps or an admin can mark a bundle deployed.');
      return 'deployed';
    case 'reopen':
      // An approval is final: a changed bundle is a new bundle with its own review.
      if (status !== 'review_pending' && status !== 'changes_requested') break;
      if (!own && !caller.groups.includes('admin')) throw new RuleError(403, 'Only the person who built the bundle can reopen it.');
      return 'draft';
  }
  throw new RuleError(409, `A bundle that is ${status.replace('_', ' ')} cannot take “${action.replace('_', ' ')}”.`);
}

/** An edit is allowed only before review, only by its author; it always returns the bundle to draft. */
export function canEdit(status: Status, caller: Caller, createdBy: string): boolean {
  return (status === 'draft' || status === 'changes_requested') && (caller.email === createdBy || caller.groups.includes('admin'));
}

export type CheckStatus = 'passed' | 'failed' | 'running' | 'not_started' | 'skipped';
export interface CheckResult { check: string; status: CheckStatus; detail: string }

/** Parse verify.sh output: one JSON object per line. Other lines are ignored, never guessed at. */
export function parseVerify(output: unknown): CheckResult[] {
  if (typeof output !== 'string') throw new RuleError(400, 'Paste the output of verify.sh as text.');
  if (output.length > 65536) throw new RuleError(413, 'That output is over 64 KB. Paste only what verify.sh printed.');
  const allowed: CheckStatus[] = ['passed', 'failed', 'running', 'not_started', 'skipped'];
  const out: CheckResult[] = [];
  for (const line of output.split(/\r?\n/)) {
    const t = line.trim();
    if (!t.startsWith('{')) continue;
    try {
      const o = JSON.parse(t) as Record<string, unknown>;
      const status = String(o.status ?? '') as CheckStatus;
      if (typeof o.check !== 'string' || !allowed.includes(status)) continue;
      out.push({ check: o.check.slice(0, 200), status, detail: String(o.detail ?? '').slice(0, 600) });
    } catch { /* not a result line */ }
    if (out.length >= 60) break;
  }
  if (!out.length) throw new RuleError(400, 'No check results found. verify.sh prints one JSON line per check.');
  return out;
}

/** Array claims arrive from the HTTP API JWT authorizer as "[a b]"; accept that or a real array. */
export function parseGroups(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String);
  if (typeof raw !== 'string' || !raw) return [];
  return raw.replace(/^\[|\]$/g, '').split(/[\s,]+/).filter(Boolean);
}
