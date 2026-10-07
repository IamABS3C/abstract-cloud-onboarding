import { expect, it } from 'vitest';
import { type Guide, pathToPlan, planSteps, plansUsing, walk } from '../src/guides';

const step = (stage: string, extra: object = {}) => ({ stage, who: 'Admin', where: 'Console', do: 'Do it.', ...extra });
const g: Guide = {
  cloud: 'aws', title: 'Set up AWS', intro: 'Intro.', start: 'where',
  before: [step('assess')], after: [step('cleanup')],
  questions: [
    { id: 'where', ask: 'Where are your logs?', options: [{ label: 'In S3', next: 'shape' }, { label: 'Kinesis', next: 'plan:kinesis' }] },
    { id: 'shape', ask: 'What is in the bucket?', options: [{ label: 'One source', next: 'plan:read' }, { label: 'Several', next: 'plan:split' }] },
  ],
  plans: [
    { id: 'read', title: 'Read role', fits: 'f', why: 'w', steps: [step('source', { template: 'aws-read' })] },
    { id: 'split', title: 'Split', fits: 'f', why: 'w', steps: [step('source', { choose_template: ['aws-a', 'aws-b'] })] },
    { id: 'kinesis', title: 'Kinesis', fits: 'f', why: 'w', steps: [step('source', { template: 'aws-k' })] },
  ],
};

it('follows the answers to the next question', () => {
  const r = walk(g, [0]);
  expect(r.answered.map((a) => a.question.id)).toEqual(['where']);
  expect(r.question?.id).toBe('shape');
  expect(r.plan).toBeNull();
});

it('reaches a plan and keeps the trail of answers', () => {
  const r = walk(g, [0, 1]);
  expect(r.plan?.id).toBe('split');
  expect(r.answered.map((a) => a.option.label)).toEqual(['In S3', 'Several']);
  expect(r.question).toBeNull();
});

it('an unknown answer falls back to the first question', () => {
  for (const bad of [[7], [0, 9], [-1], [Number.NaN]]) {
    const r = walk(g, bad);
    expect(r.question?.id).toBe('where');
    expect(r.answered).toEqual([]);
    expect(r.plan).toBeNull();
  }
});

it('answers past a plan are ignored', () => {
  expect(walk(g, [1, 0, 0]).plan?.id).toBe('kinesis');
});

it('a plan runs check first, its own steps, then clean up', () => {
  expect(planSteps(g, g.plans[0]!).map((s) => s.stage)).toEqual(['assess', 'source', 'cleanup']);
});

it('finds the answers that lead to a plan, for a shareable link', () => {
  expect(pathToPlan(g, 'split')).toEqual([0, 1]);
  expect(pathToPlan(g, 'kinesis')).toEqual([1]);
  expect(pathToPlan(g, 'nope')).toBeNull();
});

it('lists the plans that use a template', () => {
  expect(plansUsing({ aws: g }, 'aws-b').map((p) => p.plan.id)).toEqual(['split']);
  expect(plansUsing({ aws: g }, 'aws-read').map((p) => [p.cloud, p.plan.title])).toEqual([['aws', 'Read role']]);
  expect(plansUsing({ aws: g }, 'unused')).toEqual([]);
});
