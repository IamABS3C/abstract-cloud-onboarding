// The guided setup, as `python -m tools.templates catalog` writes it from tools/guides/<cloud>.yml.
// The same data renders docs/<cloud>/GUIDE.md in the public repository, so the two never disagree.
import type { Cloud } from './catalog';

export type Stage = 'assess' | 'foundation' | 'source' | 'verify' | 'cleanup';
export interface Step {
  stage: Stage | string; who: string; where: string; do: string; commands?: string;
  template?: string; choose_template?: string[]; set?: Record<string, unknown>;
  needs?: string[]; gives?: string[]; verify?: string; note?: string; optional?: boolean;
  warning?: string; abstract?: { integration: string; fields: { field: string; value: string }[] };
  /** Google's documentation for the step, resolved from its topic ids by the catalog build. */
  docs?: { title: string; url: string }[];
}
export interface Option { label: string; help?: string; next: string }
export interface Question { id: string; ask: string; help?: string; options: Option[] }
export interface Plan { id: string; title: string; fits: string; why: string; ruled_out?: string[]; steps: Step[] }
export interface Guide {
  cloud: Cloud; title: string; intro: string; start: string; walkthrough?: string;
  before?: Step[]; after?: Step[]; questions: Question[]; plans: Plan[];
  advanced?: { template: string; why: string }[]; gaps?: string[];
  /** Templates whose records Abstract does not keep today: listed, never a plan step. */
  not_collected?: { template: string; why: string }[];
}
export interface GuidesFile { version: 1; guides: Partial<Record<Cloud, Guide>> }

export const STAGES: { id: Stage; label: string }[] = [
  { id: 'assess', label: 'Check first' }, { id: 'foundation', label: 'Foundation' }, { id: 'source', label: 'Set up' },
  { id: 'verify', label: 'Verify' }, { id: 'cleanup', label: 'Clean up' },
];

export interface Walk { answered: { question: Question; option: Option; index: number }[]; question: Question | null; plan: Plan | null }

/** Follow answers (option indexes, from the URL) from the first question. A link with any answer
 *  that names no option starts over at the first question, so a stale or edited link never shows a
 *  plan the reader did not choose. */
export function walk(g: Guide, answers: number[]): Walk {
  const byId = new Map(g.questions.map((q) => [q.id, q]));
  const first = (byId.get(g.start) ?? g.questions[0])!;   // the gate guarantees start names a question
  const fresh: Walk = { answered: [], question: first, plan: null };
  const answered: Walk['answered'] = [];
  let question: Question = first;
  for (const a of answers) {
    const option = Number.isInteger(a) ? question.options[a] : undefined;
    if (!option) return fresh;
    answered.push({ question, option, index: a });
    if (option.next.startsWith('plan:')) {
      const plan = g.plans.find((p) => p.id === option.next.slice(5));
      return plan ? { answered, question: null, plan } : fresh;   // answers after a plan are ignored
    }
    const next = byId.get(option.next);
    if (!next) return fresh;
    question = next;
  }
  return { answered, question, plan: null };
}

/** The plan as it runs: the guide's shared opening steps, the plan's own, then the shared closing ones. */
export const planSteps = (g: Guide, p: Plan): Step[] => [...(g.before ?? []), ...p.steps, ...(g.after ?? [])];

export const stepTemplates = (s: Step): string[] => [...(s.template ? [s.template] : []), ...(s.choose_template ?? [])];

/** The answers that lead to a plan, so a template page can link straight to it. */
export function pathToPlan(g: Guide, planId: string): number[] | null {
  const byId = new Map(g.questions.map((q) => [q.id, q]));
  const search = (qid: string, seen: Set<string>): number[] | null => {
    const q = byId.get(qid);
    if (!q || seen.has(qid)) return null;
    for (const [i, o] of q.options.entries()) {
      if (o.next === `plan:${planId}`) return [i];
      const rest = o.next.startsWith('plan:') ? null : search(o.next, new Set([...seen, qid]));
      if (rest) return [i, ...rest];
    }
    return null;
  };
  return search(g.start, new Set());
}

/** Every plan, in every guide, with a step that deploys this template. */
export function plansUsing(guides: Partial<Record<Cloud, Guide>>, templateId: string): { cloud: Cloud; plan: Plan }[] {
  const out: { cloud: Cloud; plan: Plan }[] = [];
  for (const [cloud, g] of Object.entries(guides) as [Cloud, Guide][]) {
    for (const plan of g.plans) {
      if (planSteps(g, plan).some((s) => stepTemplates(s).includes(templateId))) out.push({ cloud, plan });
    }
  }
  return out;
}

export const setupLink = (cloud: Cloud, answers: number[]) => `/setup/${cloud}${answers.length ? `?a=${answers.join('.')}` : ''}`;
export const parseAnswers = (q: string | null): number[] => (q ? q.split('.').filter(Boolean).map((x) => (/^\d+$/.test(x) ? Number(x) : Number.NaN)) : []);

let cache: Promise<GuidesFile> | null = null;
export const loadGuides = () => (cache ??= fetch('/catalog/guides.json', { cache: 'no-cache' })
  .then((r) => { if (!r.ok) throw new Error(`The setup guides did not load (HTTP ${r.status}).`); return r.json() as Promise<GuidesFile>; })
  .catch((e) => { cache = null; throw e; }));
