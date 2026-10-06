// Pure rules for the API, unit-tested in test/rules.test.ts.

export interface Caller { email: string; groups: string[] }

export class RuleError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

/** Array claims arrive from the HTTP API JWT authorizer as "[a b]"; accept that or a real array. */
export function parseGroups(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String);
  if (typeof raw !== 'string' || !raw) return [];
  return raw.replace(/^\[|\]$/g, '').split(/[\s,]+/).filter(Boolean);
}

/** The only three routes. Customers read the public catalog from the site, never from here. */
export function route(method: string, rawPath: string): 'health' | 'me' | 'staff' | null {
  const path = rawPath.replace(/\/+$/, '') || '/';
  if (method !== 'GET') return null;
  return path === '/health' ? 'health' : path === '/me' ? 'me' : path === '/staff' ? 'staff' : null;
}
