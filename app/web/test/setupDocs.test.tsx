import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import type { Step } from '../src/guides';
import { StepCard } from '../src/pages/Setup';

const docs = [
  { title: 'Pull subscriptions', url: 'https://docs.cloud.google.com/pubsub/docs/pull' },
  { title: 'Enable, disable, or change billing for a project', url: 'https://docs.cloud.google.com/billing/docs/how-to/modify-project#enable_billing_for_an_existing_project' },
];
const step: Step = { stage: 'source', who: 'Cloud admin', where: 'Cloud Shell', do: 'Create the subscription.', docs };
const card = (s: Step) => renderToStaticMarkup(<StepCard n={1} s={s} byId={new Map()} />);

it('lists the step\'s Google documentation by page title, opening in a new tab', () => {
  const html = card(step);
  expect(html).toContain('Google documentation');
  for (const d of docs) {
    const a = new RegExp(`<a [^>]*href="${d.url.replace(/[.?*+^$()[\]\\|{}]/g, '\\$&')}"[^>]*>${d.title}</a>`).exec(html)?.[0];
    expect(a, d.title).toBeDefined();
    expect(a).toContain('target="_blank"');
    expect(a).toContain('rel="noopener noreferrer"');
  }
});

it('a step without documentation shows no documentation line', () => {
  const { docs: _, ...bare } = step;
  expect(card(bare)).not.toContain('Google documentation');
});
