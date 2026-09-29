// The catalog as app/catalog/build_catalog.py writes it. Every fact on screen comes from here.

export type Cloud = 'aws' | 'azure' | 'gcp';
export type Tier = 'deployed' | 'planned' | 'validated' | 'schema-reviewed' | 'cited' | 'not-graded';

export interface Param {
  name: string; type: string; description: string;
  default: unknown; default_is_expression: boolean; required: boolean; secret: boolean; allowed: unknown[] | null;
}
export interface Format {
  kind: string; label: string; path: string; recommended?: boolean; tier: Tier; target_scope?: string;
  files: string[]; parameters: Param[]; zip?: { key: string; name: string; folder: string; size: number };
}
export interface Permission { who: string; role: string; scope: string; why?: string }
export interface Check { check: string; command?: string; healthy?: string }
export interface Decision { question: string; why: string; options: { value: string; note: string }[] }
export interface Trouble { symptom: string; cause: string; fix: string }
export interface Entry {
  id: string; cloud: Cloud; title: string; summary: string; category: string; scope: string; transport: string;
  corpus: string | null; tier: Tier; tier_evidence: string; formats: Format[];
  depends_on_paths?: string[]; depends_on_files: string[]; deploy_command?: string;
  creates?: string[]; never_touches?: string[]; permissions?: Permission[]; prerequisites?: string[];
  verification?: Check[]; cost?: string; when_to_use?: string; when_not_to_use?: string;
  decisions?: Decision[]; troubleshooting?: Trouble[]; sources: string[];
  diagram?: string | null; deploy?: { azure_portal: string | null; launch_stack: boolean; shell: Cloud };
}
export interface GuideStep {
  n: number; title: string; what: string; why: string; optional?: boolean; choices?: string[];
  needs?: { role: string; where: string; for: string }[]; creates?: string[]; manual?: string; note?: string;
  terraform?: string; templates?: string[]; verify: string;
}
export interface Guide { title: string; intro: string; script: string; walkthrough: string; minutes: number; steps: GuideStep[]; more?: string[]; zip?: { name: string } }
export interface Catalog {
  version: number;
  source: { repo: string; commit: string; hash?: string; built_at: string };
  entries: Entry[];
  held: { path: string; reason: string }[];
  docs: { path: string; title: string }[];
  guides?: Record<string, Guide>;
  files: Record<string, { size: number; sha256: string }>;
}

export const CLOUDS: { id: Cloud; label: string; badge: string; name: string }[] = [
  { id: 'aws', label: 'AWS', badge: 'AWS', name: 'Amazon Web Services' },
  { id: 'azure', label: 'Azure', badge: 'AZURE', name: 'Microsoft Azure' },
  { id: 'gcp', label: 'Google Cloud', badge: 'GCP', name: 'Google Cloud' },
];

export const TIER: Record<Tier, { label: string; dot: string; means: string; rank: number }> = {
  deployed: { label: 'Deployed', dot: '#0AB16B', means: 'ran against a real account', rank: 0 },
  planned: { label: 'Planned', dot: '#009EFC', means: 'plan or what-if against real credentials', rank: 1 },
  validated: { label: 'Validated', dot: '#F5C518', means: 'compiler or linter passed', rank: 2 },
  'schema-reviewed': { label: 'Schema-reviewed', dot: '#FF800A', means: 'written to the provider schema, never run', rank: 3 },
  cited: { label: 'Cited', dot: '#A09B9E', means: 'reproduced from named vendor documentation', rank: 4 },
  'not-graded': { label: 'Not graded', dot: '#807B7D', means: 'not in the evidence corpus yet', rank: 5 },
};

/** One order everywhere: set up first, then sources, access, destinations, monitoring, archive. */
export const KINDS: { id: string; label: string }[] = [
  { id: 'foundation', label: 'Set up first' }, { id: 'source', label: 'Source' }, { id: 'access', label: 'Access' },
  { id: 'destination', label: 'Destination' }, { id: 'monitoring', label: 'Monitoring' }, { id: 'archive', label: 'Archive' },
];
export const kindRank = (c: string) => { const i = KINDS.findIndex((k) => k.id === c); return i < 0 ? 99 : i; };
export const kindName = (c: string) => KINDS.find((k) => k.id === c)?.label ?? c;
export const recommended = (e: Entry): Format => e.formats.find((f) => f.recommended) ?? e.formats[0]!;
export const KIND: Record<string, string> = {
  cloudformation: 'CloudFormation', terraform: 'Terraform', bicep: 'Bicep', 'arm-json': 'ARM JSON', 'arm-ui': 'Portal form',
  shell: 'Shell', powershell: 'PowerShell', 'azure-cli': 'Azure CLI', kql: 'KQL', config: 'Parameter file',
};
export const kindLabel = (k: string) => KIND[k] ?? k;
export const formatsLabel = (e: Entry) => [...new Set(e.formats.map((f) => kindLabel(f.kind)))].join(' · ');
export const byCloud = (c: Catalog, cloud: Cloud) => c.entries.filter((e) => e.cloud === cloud);

/** The strongest tier among a cloud's recommended paths, for the cloud card. */
export function bestTier(entries: Entry[]): Tier {
  return entries.map((e) => e.tier).sort((a, b) => TIER[a].rank - TIER[b].rank)[0] ?? 'not-graded';
}

/** A parameter the builder may prefill: not a secret, and its default is a literal. */
export const fillable = (p: Param) => !p.secret;
export function defaultText(p: Param): string {
  if (p.default === null || p.default === undefined) return '';
  if (p.default_is_expression) return '';
  return typeof p.default === 'object' ? JSON.stringify(p.default) : String(p.default);
}
