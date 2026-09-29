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

export interface LinkFormat { kind: string; path: string; recommended?: boolean; zip?: { key: string; name: string; folder: string } }
export interface LinkEntry { id: string; cloud: string; formats: LinkFormat[]; deploy?: { launch_stack?: boolean } }

const REGION = /^[a-z]{2}-[a-z]+-\d$/;

/** Which entry and format a link is for, checked against the catalog: nothing else can be presigned. */
export function pickFormat(raw: unknown, entries: LinkEntry[]): { entry: LinkEntry; format: LinkFormat; region: string } {
  const b = (raw ?? {}) as Record<string, unknown>;
  const entry = entries.find((e) => e.id === b.entryId);
  if (!entry) throw new RuleError(404, 'No such template.');
  const i = Number(b.format ?? entry.formats.findIndex((f) => f.recommended));
  const format = Number.isInteger(i) ? entry.formats[i] : undefined;
  if (!format?.zip) throw new RuleError(404, 'No such format for this template.');
  const region = String(b.region ?? 'us-east-1');
  if (!REGION.test(region)) throw new RuleError(400, 'Region looks wrong, for example us-east-1.');
  return { entry, format, region };
}

/** The one-line command that fetches a template into a cloud shell and opens its folder. */
export function shellCommand(zipUrl: string, folder: string): string {
  return `curl -fsSL '${zipUrl}' -o abstract-template.zip && unzip -oq abstract-template.zip && cd '${folder}' && ls`;
}

/** The CloudFormation console's create-stack page, preloaded with a template URL. */
export function launchStackUrl(templateUrl: string, region: string, stackName: string): string {
  return `https://${region}.console.aws.amazon.com/cloudformation/home?region=${region}#/stacks/create/review?templateURL=${encodeURIComponent(templateUrl)}&stackName=${encodeURIComponent(stackName)}`;
}

/** The Cloud Shell command for a guided setup: fetch it, open its folder, open the walkthrough panel. */
export function guideCommand(zipUrl: string, folder: string, walkthrough: string, script: string): string {
  return `curl -fsSL '${zipUrl}' -o abstract-setup.zip && unzip -oq abstract-setup.zip && cd '${folder}' && chmod +x ${script} && (cloudshell launch-tutorial ${walkthrough} 2>/dev/null || ./${script})`;
}
