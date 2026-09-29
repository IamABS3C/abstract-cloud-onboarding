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

let catalogPromise: Promise<Catalog> | null = null;
export const api = {
  catalog: () => (catalogPromise ??= call<Catalog>('GET', '/catalog').catch((e) => { catalogPromise = null; throw e; })),
  links: (entryId: string, format: number, region?: string) => call<{ download: string; shell: string; launchStack?: string; expiresInSeconds: number }>('POST', '/links', { entryId, format, region }),
  guideLinks: (guide: string) => call<{ download: string; shell: string; expiresInSeconds: number }>('POST', '/links', { guide }),
  files: (paths: string[]) => call<{ files: { path: string; sha256: string; content: string; encoding?: 'base64' }[] }>('POST', '/files', { paths }),
};
