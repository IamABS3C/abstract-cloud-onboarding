import { Link } from 'react-router';
import { api } from '../api';
import type { Scenario } from '../catalog';
import { loadGuides } from '../guides';
import { Failure, Hero, Loading, useAsync } from '../ui';
import { CATEGORY_LABEL, type FailureMode, groupScenarios, needsOf, planLinkFor } from '../useCases';

function LaunchpadNote() {
  return (
    <div className="callout callout--info" style={{ marginBottom: 20 }}>
      <strong>Two teams, or no events arriving? Use the AWS Launchpad.</strong>
      <span className="small">
        When the person with the Abstract API key and the person with AWS access are different people, the Launchpad
        keeps them on one External ID: the Abstract side mints it once, the AWS side builds the role with it, and the
        deployment record comes back to create the integration. Its Diagnose view walks an existing configuration
        and says which link is broken. It runs on your own machine, because it holds the customer's API key in the
        browser tab, and the hosted copy never accepts one. From a clone of this repository:
      </span>
      <pre className="code" style={{ margin: 0 }}>python3 tools/launchpad/launchpad.py</pre>
      <span className="small muted">Python 3.8 or later, no packages. It opens http://127.0.0.1:8321 in your browser. Add --light for the eight-step version customers get.</span>
    </div>
  );
}

function ScenarioCard({ s, plan }: { s: Scenario; plan: { title: string; href: string } | null }) {
  const needs = needsOf(s);
  const steps = (s.manualSteps as string[] | undefined) ?? [];
  const failures = (s.failureModes as FailureMode[] | undefined) ?? [];
  const integration = typeof s.abstractIntegration === 'string' && s.abstractIntegration !== 'none' ? s.abstractIntegration : null;
  const role = typeof s.roleFamily === 'string' && s.roleFamily !== 'none' ? s.roleFamily : null;
  return (
    <article className="card card--pad" id={s.id}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'baseline', flexWrap: 'wrap' }}>
        <h3 style={{ margin: 0, fontSize: 16 }}>{s.title}</h3>
        <span className="chip">{s.difficulty}</span>
      </div>
      <p className="small" style={{ margin: '8px 0 0' }}><b>When to use it.</b> {s.whenToUse}</p>
      <p className="small" style={{ margin: '8px 0 0' }}>
        <b>What it needs.</b> {needs.length ? needs.join(', ') : 'No inputs.'}
        {role ? <> Role template <span className="mono">{role}</span>.</> : null}
        {integration ? <> Abstract integration <span className="mono">{integration}</span>.</> : null}
      </p>
      <p className="small" style={{ margin: '8px 0 0' }}>
        {plan
          ? <>Guide plan: <Link to={plan.href}>{plan.title}</Link></>
          : <span className="muted">No guide plan covers this one yet.</span>}
      </p>
      {(steps.length > 0 || failures.length > 0) && (
        <details style={{ marginTop: 8 }}>
          <summary className="small" style={{ cursor: 'pointer' }}>Steps and what goes wrong</summary>
          {steps.length > 0 && <ol className="small" style={{ margin: '8px 0 0 18px' }}>{steps.map((x, i) => <li key={i}>{x}</li>)}</ol>}
          {failures.length > 0 && (
            <ul className="small" style={{ margin: '8px 0 0 18px' }}>{failures.map((f, i) => (
              <li key={i}><b>{f.symptom}</b>{f.cause ? <> Cause: {f.cause}</> : null}{f.fix ? <> Fix: {f.fix}</> : null}</li>))}</ul>
          )}
        </details>
      )}
    </article>
  );
}

export function UseCases() {
  const s = useAsync(() => api.staff(), []);
  // The plan links are a convenience: a guide file that fails to load costs the links, not the page.
  const g = useAsync(() => loadGuides().catch(() => null), []);
  const guide = g.data?.guides.aws;
  return (
    <main className="page">
      <Hero eyebrow="Staff" title="AWS use cases from the Launchpad" lede="Read-only. Each scenario says when to use it, what it needs, how hard it is, and which guide plan sets it up." />
      <LaunchpadNote />
      {s.loading ? <Loading what="use cases" /> : s.error ? <Failure what="Use cases" error={s.error} retry={s.reload} /> : (
        groupScenarios(s.data!.scenarios).map(({ category, items }) => (
          <section key={category} style={{ marginBottom: 24 }}>
            <h2 style={{ fontSize: 20, lineHeight: "26px", fontWeight: 800, margin: "0 0 10px" }}>{CATEGORY_LABEL[category] ?? category}</h2>
            <div className="list">{items.map((x) => <ScenarioCard key={x.id} s={x} plan={planLinkFor(guide, x.id)} />)}</div>
          </section>
        ))
      )}
    </main>
  );
}
