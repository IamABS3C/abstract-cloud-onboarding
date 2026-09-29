// Pure rules for the API, unit-tested in test/rules.test.ts.

export interface Caller { email: string; groups: string[] }

export class RuleError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

export const MAX_BATCH_BYTES = 4_500_000;

/**
 * The only files the API serves are the ones the built catalog lists. Anything else in the
 * bucket, or anything someone guesses, is refused, never looked up.
 */
export function checkPaths(raw: unknown, files: Record<string, { size: number }>): string[] {
  if (!Array.isArray(raw) || !raw.length || raw.length > 400) throw new RuleError(400, 'Ask for 1 to 400 files.');
  const paths = [...new Set(raw.map(String))];
  const unknown = paths.filter((p) => !Object.prototype.hasOwnProperty.call(files, p));
  if (unknown.length) throw new RuleError(404, `Not in the catalog: ${unknown.slice(0, 3).join(', ')}`);
  if (paths.reduce((n, p) => n + files[p]!.size, 0) > MAX_BATCH_BYTES) throw new RuleError(413, 'Too many bytes in one request. Ask for fewer files.');
  return paths;
}

/** Array claims arrive from the HTTP API JWT authorizer as "[a b]"; accept that or a real array. */
export function parseGroups(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String);
  if (typeof raw !== 'string' || !raw) return [];
  return raw.replace(/^\[|\]$/g, '').split(/[\s,]+/).filter(Boolean);
}
