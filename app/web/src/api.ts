import { currentUser, signIn } from './auth';
import type { Catalog } from './catalog';
import { config } from './config';

export class ApiError extends Error { constructor(readonly status: number, message: string) { super(message); } }

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const me = await currentUser();
  if (!me) { await signIn(); throw new ApiError(401, 'Signing in again.'); }
  const r = await fetch(`${config().apiUrl}${path}`, {
    method, headers: { authorization: `Bearer ${me.token}`, ...(body ? { 'content-type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401) { await signIn(); throw new ApiError(401, 'Signing in again.'); }
  const j = await r.json().catch(() => ({ detail: `The API answered ${r.status} with no readable body.` }));
  if (!r.ok) throw new ApiError(r.status, (j as { detail?: string }).detail ?? `The API answered ${r.status}.`);
  return j as T;
}

export type Status = 'draft' | 'review_pending' | 'changes_requested' | 'approved' | 'deployed';
export type ParamValue = string | number | boolean;
export interface BundleItem { entryId: string; formatKind: string; params: Record<string, ParamValue> }
export interface Target { resourceGroup?: string; location?: string; managementGroupId?: string; awsRegion?: string; stackPrefix?: string }
export interface CheckResult { check: string; status: 'passed' | 'failed' | 'running' | 'not_started' | 'skipped'; detail: string }
export interface Bundle {
  id: string; name: string; workspace: string; cloud: 'aws' | 'azure' | 'gcp'; status: Status; items: BundleItem[]; target: Target;
  createdBy: string; createdAt: string; updatedAt: string; reviewedBy?: string; catalogCommit: string; catalogHash?: string;
  verify?: { at: string; by: string; results: CheckResult[] };
  events?: { type: string; by: string; at: string; note?: string; from?: Status; to?: Status }[];
}
export interface BundleRow { id: string; name: string; workspace: string; cloud: Bundle['cloud']; status: Status; createdBy: string; updatedAt: string; reviewedBy?: string; itemCount: number; entryIds: string[] }

let catalogPromise: Promise<Catalog> | null = null;
export const api = {
  catalog: () => (catalogPromise ??= call<Catalog>('GET', '/catalog').catch((e) => { catalogPromise = null; throw e; })),
  files: (paths: string[]) => call<{ files: { path: string; sha256: string; content: string }[] }>('POST', '/files', { paths }),
  bundles: () => call<{ bundles: BundleRow[] }>('GET', '/bundles'),
  bundle: (id: string) => call<Bundle>('GET', `/bundles/${id}`),
  create: (b: Pick<Bundle, 'name' | 'workspace' | 'cloud' | 'items' | 'target'>) => call<Bundle>('POST', '/bundles', b),
  update: (id: string, b: Pick<Bundle, 'name' | 'workspace' | 'cloud' | 'items' | 'target'>) => call<Bundle>('PUT', `/bundles/${id}`, b),
  act: (id: string, action: string, note?: string) => call<Bundle>('POST', `/bundles/${id}/actions`, { action, note }),
  verify: (id: string, output: string) => call<Bundle>('POST', `/bundles/${id}/verify`, { output }),
};

export const STATUS: Record<Status, { label: string; tone: 'gray' | 'yellow' | 'red' | 'green' | 'blue' }> = {
  draft: { label: 'Draft', tone: 'gray' },
  review_pending: { label: 'Review pending', tone: 'yellow' },
  changes_requested: { label: 'Changes requested', tone: 'red' },
  approved: { label: 'Approved', tone: 'green' },
  deployed: { label: 'Delivered', tone: 'blue' },
};
