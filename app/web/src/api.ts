import { currentUser, signIn } from './auth';
import type { StaffCatalog } from './catalog';
import { config } from './config';

export class ApiError extends Error { constructor(readonly status: number, message: string) { super(message); } }

async function call<T>(path: string): Promise<T> {
  const me = await currentUser();
  if (!me) { await signIn(); throw new ApiError(401, 'Signing in again.'); }
  const r = await fetch(`${config()!.apiUrl}${path}`, { headers: { authorization: `Bearer ${me.token}` } });
  if (r.status === 401) { await signIn(); throw new ApiError(401, 'Signing in again.'); }
  const j = await r.json().catch(() => ({ detail: `The API answered ${r.status} with no readable body.` }));
  if (!r.ok) throw new ApiError(r.status, (j as { detail?: string }).detail ?? `The API answered ${r.status}.`);
  return j as T;
}

let staffPromise: Promise<StaffCatalog> | null = null;
export const api = {
  staff: () => (staffPromise ??= call<StaffCatalog>('/staff').catch((e) => { staffPromise = null; throw e; })),
};
