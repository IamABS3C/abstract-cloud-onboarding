import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import type { Scenario } from '../src/catalog';
import type { Guide } from '../src/guides';
import { SCENARIO_PLAN, UNMAPPED_ON_PURPOSE, groupScenarios, needsOf, planLinkFor } from '../src/useCases';

const aws = readFileSync(new URL('../../../tools/guides/aws.yml', import.meta.url), 'utf8');
const scenarios = JSON.parse(readFileSync(new URL('../../../tools/launchpad/data/scenarios.json', import.meta.url), 'utf8')).scenarios as Scenario[];

it('every curated plan link names a plan the AWS guide really has', () => {
  for (const [sid, pid] of Object.entries(SCENARIO_PLAN)) {
    expect(aws, `${sid} -> ${pid}`).toMatch(new RegExp(`^  - id: ${pid}$`, 'm'));
  }
});

it('every curated link starts from a scenario the Launchpad really has', () => {
  const ids = new Set(scenarios.map((s) => s.id));
  for (const sid of Object.keys(SCENARIO_PLAN)) expect(ids.has(sid), sid).toBe(true);
});

const g: Guide = {
  cloud: 'aws', title: 't', intro: 'i', start: 'where',
  questions: [{ id: 'where', ask: 'Where?', options: [{ label: 'CW', next: 'plan:cloudwatch' }, { label: 'Other', next: 'plan:x' }] }],
  plans: [{ id: 'cloudwatch', title: 'Let Abstract read CloudWatch Logs directly', fits: 'f', why: 'w', steps: [] },
          { id: 'org-trail', title: 'Unreachable plan', fits: 'f', why: 'w', steps: [] }],
};

it('links a scenario to its plan by the answers that reach it', () => {
  expect(planLinkFor(g, 'cloudwatch-logs-api-pull')).toEqual({ title: 'Let Abstract read CloudWatch Logs directly', href: '/setup/aws?a=0' });
});

it('never links a plan that is missing, unreachable, or unmapped', () => {
  expect(planLinkFor(g, 'kinesis-native-stream')).toBeNull();          // mapped, plan absent
  expect(planLinkFor({ ...g, plans: [...g.plans, { id: 'stackset', title: 'x', fits: 'f', why: 'w', steps: [] }] },
    'org-stackset-per-account-trails')).toBeNull();                    // plan present, no answer reaches it
  expect(planLinkFor(g, 'preflight-gate')).toBeNull();                 // not mapped
  expect(planLinkFor(undefined, 'cloudwatch-logs-api-pull')).toBeNull();
});

it('lists required inputs by label and groups easiest first', () => {
  const s = scenarios.find((x) => x.id === 'preflight-gate')!;
  expect(needsOf(s)).toEqual(['Log bucket name', 'Region']);
  for (const { items } of groupScenarios(scenarios)) {
    const order = items.map((x) => ['starter', 'standard', 'advanced', 'expert'].indexOf(x.difficulty));
    expect(order).toEqual([...order].sort((a, b) => a - b));
  }
});

it('scenarios whose shape no plan matches stay unlinked, even with the plan reachable', () => {
  // These once linked to a plan with the same topic that builds different infrastructure.
  const reach = (id: string): Guide => ({ ...g, questions: [{ id: 'where', ask: 'w', options: [{ label: 'x', next: `plan:${id}` }] }],
    plans: [{ id, title: id, fits: 'f', why: 'w', steps: [] }] });
  for (const [sid] of Object.entries(UNMAPPED_ON_PURPOSE)) {
    expect(SCENARIO_PLAN[sid], sid).toBeUndefined();
    for (const pid of ['existing-direct', 'org-trail', 'network-firewall']) expect(planLinkFor(reach(pid), sid), `${sid} -> ${pid}`).toBeNull();
  }
});
