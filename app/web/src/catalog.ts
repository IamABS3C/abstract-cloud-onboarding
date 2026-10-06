// The catalog as `python -m tools.templates catalog` writes it. public.json is a static file on
// this site (no sign-in); staff.json comes from the API after sign-in.

export type Cloud = 'aws' | 'azure' | 'gcp';
export interface Param { name: string; type: string; required: boolean; description: string; default?: unknown; example?: unknown; find_it?: string | null; secret: boolean }
export interface Permission { role: string; where: string; why: string }
export type VerifyStep = string | { check: string; command?: string; healthy?: string };
export interface Template {
  id: string; title: string; cloud: Cloud; role: string; scope: string; summary: string;
  when_to_use?: string; when_not_to_use?: string; cost?: string; formats: string[]; depends_on?: string[];
  creates: string[]; never_touches: string[]; permissions: Permission[]; prerequisites?: string[];
  parameters: Param[]; outputs: string[]; verify?: VerifyStep[]; abstract?: { integration: string };
  links: { repo: string; deploy_to_azure?: string; cloud_shell?: string };
  diagram: string | null; zip: { path: string; sha256: string; size: number }; launch_stack_key: string | null;
}
export interface PublicCatalog { version: 1; source: { repo: string; commit: string }; templates: Template[] }
export interface StaffTemplate { live_test: 'canary' | 'static'; lint_skip: { check: string; reason: string }[]; notes: string[] }
export interface Note { path: string; title: string; text: string }
export interface Scenario { id: string; title: string; category: string; difficulty: string; whenToUse: string; [k: string]: unknown }
export interface StaffCatalog { templates: Record<string, StaffTemplate>; notes: Note[]; scenarios: Scenario[] }

export const CLOUDS: { id: Cloud; label: string; badge: string; name: string }[] = [
  { id: 'aws', label: 'AWS', badge: 'AWS', name: 'Amazon Web Services' },
  { id: 'azure', label: 'Azure', badge: 'AZURE', name: 'Microsoft Azure' },
  { id: 'gcp', label: 'Google Cloud', badge: 'GCP', name: 'Google Cloud' },
];
/** One order everywhere: set up first, then sources, access, destinations, monitoring, archive. */
export const ROLES: { id: string; label: string }[] = [
  { id: 'foundation', label: 'Set up first' }, { id: 'source', label: 'Source' }, { id: 'access', label: 'Access' },
  { id: 'destination', label: 'Destination' }, { id: 'monitoring', label: 'Monitoring' }, { id: 'archive', label: 'Archive' },
];
export const roleRank = (r: string) => { const i = ROLES.findIndex((k) => k.id === r); return i < 0 ? 99 : i; };
export const roleName = (r: string) => ROLES.find((k) => k.id === r)?.label ?? r;
export const cloudName = (c: Cloud) => CLOUDS.find((x) => x.id === c)!.label;

export function filterTemplates(ts: Template[], f: { cloud: string; role: string; q: string }): Template[] {
  const q = f.q.trim().toLowerCase();
  return ts.filter((t) => (f.cloud === 'all' || t.cloud === f.cloud) && (!f.role || t.role === f.role)
    && (!q || `${t.title} ${t.summary} ${t.id}`.toLowerCase().includes(q)))
    .sort((a, b) => a.cloud.localeCompare(b.cloud) || roleRank(a.role) - roleRank(b.role) || a.title.localeCompare(b.title));
}

/** The CloudFormation console's create-stack page, preloaded with the public template copy. */
export function launchStackUrl(bucketUrl: string, key: string, region: string, id: string): string {
  const stackName = `abstract-${id.replace(/^aws-/, '')}`.slice(0, 120);
  return `https://${region}.console.aws.amazon.com/cloudformation/home?region=${region}#/stacks/create/review?templateURL=${encodeURIComponent(`${bucketUrl}/${key}`)}&stackName=${encodeURIComponent(stackName)}`;
}

/** The AWS chooser: which template for which situation, published with the templates. */
export const CHOOSE_AWS = 'https://github.com/IamABS3C/abstract-cloud-templates/blob/main/docs/aws/CHOOSE.md';

export const STAFF_PATHS = ['/use-cases', '/notes', '/assurance'];
export const needsSignIn = (path: string) => STAFF_PATHS.includes(path.replace(/\/+$/, '') || '/');

let pub: Promise<PublicCatalog> | null = null;
export const loadPublic = () => (pub ??= fetch('/catalog/public.json', { cache: 'no-cache' })
  .then((r) => { if (!r.ok) throw new Error(`The template catalog did not load (HTTP ${r.status}).`); return r.json() as Promise<PublicCatalog>; })
  .catch((e) => { pub = null; throw e; }));
