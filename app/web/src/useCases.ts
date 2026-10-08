// The Launchpad's AWS scenarios (tools/launchpad/data/scenarios.json), shaped for reading.
import type { Scenario } from './catalog';
import { type Guide, pathToPlan, setupLink } from './guides';

/** Scenario id -> the AWS guide plan that builds the SAME shape. Curated by hand: the two
 *  files grew separately and share no key. Matching the shape (new vs existing resources, one
 *  queue vs several) matters more than matching the topic: a link that builds something else
 *  is worse than no link. Deliberately NOT mapped (see UNMAPPED_ON_PURPOSE). */
export const SCENARIO_PLAN: Record<string, string> = {
  's3-new-bucket-allinone': 'generic',   // new bucket, queue and role for one source (the per-source plans replaced new-direct)
  'multisource-one-bucket': 'existing-direct',
  'sns-fanout': 'existing-sns',
  'eventbridge-input-transformer': 'existing-eventbridge',
  'org-stackset-per-account-trails': 'stackset',
  'cloudwatch-logs-api-pull': 'cloudwatch',
  'kinesis-native-stream': 'kinesis',
  'security-lake-parquet': 'security-lake',
  'guardduty-s3-export': 'guardduty',
  'aws-config-generic': 'config',
  'security-hub-firehose': 'security-hub',
  'eks-control-plane-logs': 'eks',
};

/** Same topic, different shape, so no link until a plan covers them (PR #46 review). */
export const UNMAPPED_ON_PURPOSE: Record<string, string> = {
  's3-existing-direct': 'one source, one new queue; existing-direct is a queue per prefix for a multi-source bucket',
  'cloudtrail-org-trail-archive': 'the org trail already exists; org-trail creates a new one in the management account',
  'network-firewall-logs': 'logging already writes to a bucket; network-firewall is for a firewall with no logging yet',
};

/** A link to the plan only when the guide really has it AND a reader can reach it by answering
 *  the guide's questions. Never a URL that might land on "no such plan". */
export function planLinkFor(guide: Guide | undefined, scenarioId: string): { title: string; href: string } | null {
  const id = SCENARIO_PLAN[scenarioId];
  const plan = id && guide ? guide.plans.find((p) => p.id === id) : undefined;
  if (!guide || !plan) return null;
  const path = pathToPlan(guide, plan.id);
  return path ? { title: plan.title, href: setupLink('aws', path) } : null;
}

export interface ScenarioParam { key: string; label?: string; required?: boolean }
export interface FailureMode { symptom: string; cause?: string; fix?: string }

/** What the scenario needs before anyone starts: its required inputs, by label. */
export const needsOf = (s: Scenario): string[] =>
  ((s.parameters as ScenarioParam[] | undefined) ?? []).filter((p) => p.required).map((p) => p.label || p.key);

export const DIFFICULTIES = ['starter', 'standard', 'advanced', 'expert'];
const rank = (d: string) => { const i = DIFFICULTIES.indexOf(d); return i < 0 ? 99 : i; };

/** Grouped by category, easiest first within each, so the page reads top to bottom. */
export function groupScenarios(ss: Scenario[]): { category: string; items: Scenario[] }[] {
  const by = new Map<string, Scenario[]>();
  for (const s of ss) by.set(s.category, [...(by.get(s.category) ?? []), s]);
  return [...by.entries()].map(([category, items]) => ({
    category, items: items.sort((a, b) => rank(a.difficulty) - rank(b.difficulty) || a.title.localeCompare(b.title)),
  }));
}

export const CATEGORY_LABEL: Record<string, string> = {
  'core-s3': 'S3 buckets', 'aws-service': 'AWS services', 'multi-account': 'Several accounts',
  'not-in-s3': 'Sources not in S3', routing: 'Routing', operations: 'Operations', transform: 'Transforming data',
  destination: 'Abstract as a destination',
};
