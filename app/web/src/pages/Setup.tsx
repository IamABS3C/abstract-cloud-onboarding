import { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import { CLOUDS, type Cloud, type Template, loadPublic } from '../catalog';
import { type Guide, type Plan, STAGES, type Step, loadGuides, parseAnswers, pathToPlan, planSteps, setupLink, stepTemplates, walk } from '../guides';
import { stepsLink } from '../steps';
import { Back, Failure, Loading, useAsync } from '../ui';

// The clouds with a step-by-step guide (tools/guides/steps/<cloud>.yml).
const stepsFor: Cloud[] = ['gcp'];

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return <button className="btn btn--tertiary btn--sm" onClick={() => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); })}>{done ? 'Copied' : 'Copy'}</button>;
}

function TemplateCard({ t }: { t: Template }) {
  return (
    <Link to={`/templates/${t.id}`} className="card card--pad row tcard" style={{ gap: 14, color: 'var(--fg)' }}>
      {t.diagram && <img src={`/catalog/${t.diagram}`} alt="" style={{ width: 120, height: 68, objectFit: 'cover', borderRadius: 4, flexShrink: 0 }} />}
      <span className="grow"><b>{t.title}</b><span className="small muted" style={{ display: 'block' }}>{t.links.deploy_to_azure ? 'Deploy to Azure' : t.launch_stack_key ? 'Launch Stack' : t.links.cloud_shell ? 'Open in Cloud Shell' : 'Terraform or script'}, and what it creates</span></span>
      <span className="btn btn--secondary btn--sm">Open</span>
    </Link>
  );
}

/** One step of a plan. Exported for its test. */
export function StepCard({ n, s, byId }: { n: number; s: Step; byId: Map<string, Template> }) {
  const ids = stepTemplates(s);
  return (
    <li className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 10, listStyle: 'none' }}>
      <div className="row row--wrap" style={{ gap: 8 }}>
        <span className="mono" style={{ fontWeight: 700, color: 'var(--pink)' }}>{n}</span>
        <b>{s.who}</b><span className="small muted">in {s.where}</span>
        {s.optional && <span className="chip">Optional</span>}
      </div>
      <p style={{ margin: 0 }}>{s.do}</p>
      {s.warning && <div className="callout" role="note" style={{ borderLeft: '3px solid var(--amber, #f5c61e)', padding: '8px 12px', background: 'var(--well)', borderRadius: 6 }}>
        <b className="small">This changes:</b> <span className="small">{s.warning}</span></div>}
      {s.note && <p className="small muted" style={{ margin: 0 }}>{s.optional ? 'Skip it? ' : 'Note: '}{s.note}</p>}
      {s.set && <p className="small" style={{ margin: 0 }}>Set {Object.entries(s.set).map(([k, v], i) => <span key={k}>{i ? ', ' : ''}<span className="mono">{k}</span> = <span className="mono">{String(v)}</span></span>)}</p>}
      {s.commands && <div style={{ position: 'relative' }}><pre className="code">{s.commands.trim()}</pre><div style={{ position: 'absolute', top: 6, right: 6 }}><Copy text={s.commands.trim()} /></div></div>}
      {ids.length > 1 && <span className="small muted">Pick the one for your source:</span>}
      {ids.map((id) => byId.get(id)).filter(Boolean).map((t) => <TemplateCard key={t!.id} t={t!} />)}
      {s.abstract && <div className="card card--well card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <span className="small">In Abstract, add the <b>{s.abstract.integration}</b>{/integration$/i.test(s.abstract.integration) ? '' : ' integration'} and fill in:</span>
        <table className="tbl small" style={{ cursor: 'default' }}><thead><tr><th>Field</th><th>Value</th></tr></thead>
          <tbody>{s.abstract.fields.map((f) => <tr key={f.field} style={{ cursor: 'default' }}><td style={{ fontWeight: 600 }}>{f.field}</td><td className="muted">{f.value}</td></tr>)}</tbody></table>
      </div>}
      {s.verify && <p className="small" style={{ margin: 0 }}><b>Check:</b> {s.verify}</p>}
      {s.docs?.length ? <p className="small" style={{ margin: 0 }}><span className="muted">Google documentation: </span>
        {s.docs.map((d, i) => <span key={d.url}>{i ? ' · ' : ''}<a href={d.url} target="_blank" rel="noopener noreferrer">{d.title}</a></span>)}</p> : null}
    </li>
  );
}

/** The plan's own link, shown in full: the answers are in it, so whoever opens it lands on this plan. */
function ShareLink({ g, plan, cloud }: { g: Guide; plan: Plan; cloud: Guide['cloud'] }) {
  const path = pathToPlan(g, plan.id);
  if (!path) return null;
  const url = `${location.origin}${setupLink(cloud, path)}`;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <span className="small muted">Send this plan to a customer or a colleague. No sign-in needed:</span>
      <div className="row" style={{ gap: 8 }}>
        <input className="mono small" readOnly value={url} aria-label="Link to this plan" onFocus={(e) => e.currentTarget.select()}
          style={{ flex: 1, minWidth: 0, padding: '6px 8px', borderRadius: 6, border: '1px solid var(--line)', background: 'var(--well)', color: 'var(--fg)' }} />
        <Copy text={url} />
      </div>
    </div>
  );
}

/** Every plan with its link, so a plan can be picked and shared without answering the questions. */
function AllPlans({ g }: { g: Guide }) {
  return (
    <details className="card card--pad">
      <summary className="small" style={{ cursor: 'pointer', fontWeight: 600 }}>Already know what you need? Every {g.title.replace(/^Set up /, '')} plan</summary>
      <ul className="list" style={{ marginTop: 10 }}>{g.plans.map((p) => {
        const path = pathToPlan(g, p.id);
        return path ? <li key={p.id} className="li" style={{ display: 'block' }}><Link to={setupLink(g.cloud, path)}><b>{p.title}</b></Link><span className="small muted" style={{ display: 'block' }}>{p.fits}</span></li> : null;
      })}</ul>
    </details>
  );
}

function PlanView({ g, plan, byId }: { g: Guide; plan: Plan; byId: Map<string, Template> }) {
  const steps = planSteps(g, plan).map((s, i) => ({ s, n: i + 1 }));
  return (
    <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }} aria-labelledby="h-plan">
      <div className="card card--pad card--accent" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <span className="section-label">Your plan</span>
        <h2 id="h-plan" className="card__title" style={{ fontSize: 20 }}>{plan.title}</h2>
        <p style={{ margin: 0 }}><b>Fits when:</b> {plan.fits}</p>
        <p style={{ margin: 0 }}><b>Why this way:</b> {plan.why}</p>
        {plan.ruled_out?.map((r) => <p key={r} className="small muted" style={{ margin: 0 }}>Not chosen: {r}</p>)}
        <ShareLink cloud={g.cloud} plan={plan} g={g} />
      </div>
      {STAGES.map((st) => {
        const here = steps.filter((x) => x.s.stage === st.id);
        return here.length ? <section key={st.id} style={{ display: 'flex', flexDirection: 'column', gap: 10 }} aria-label={st.label}>
          <h3 className="section-label">{st.label}</h3>
          <ol style={{ display: 'flex', flexDirection: 'column', gap: 10, margin: 0, padding: 0 }}>{here.map(({ s, n }) => <StepCard key={n} n={n} s={s} byId={byId} />)}</ol>
        </section> : null;
      })}
      {g.not_collected?.length ? <section className="card card--pad card--well"><h3 className="section-label" style={{ marginBottom: 8 }}>Not collected by Abstract yet</h3><p className="li" style={{ margin: '0 0 8px' }}>Abstract does not keep these records today, so deploying one of these templates costs money in the cloud and adds nothing in Abstract.</p><ul className="list">{g.not_collected.map((x) => <li key={x.template} className="li"><code>{x.template}</code>: {x.why}</li>)}</ul></section> : null}
      {g.gaps?.length ? <section className="card card--pad card--well"><h3 className="section-label" style={{ marginBottom: 8 }}>Not covered yet</h3><ul className="list">{g.gaps.map((x) => <li key={x} className="li">{x}</li>)}</ul></section> : null}
    </section>
  );
}

function Guided({ g, templates, repo }: { g: Guide; templates: Template[]; repo: string }) {
  const [sp] = useSearchParams();
  const answers = parseAnswers(sp.get('a'));
  const r = walk(g, answers);
  const byId = new Map(templates.map((t) => [t.id, t]));
  const kept = r.answered.map((a) => a.index);
  const walkthrough = g.walkthrough && (() => {
    const i = g.walkthrough!.lastIndexOf('/');
    return `https://shell.cloud.google.com/cloudshell/editor?cloudshell_git_repo=https://github.com/${repo}&cloudshell_git_branch=main`
      + `&cloudshell_workspace=${g.walkthrough!.slice(0, i)}&cloudshell_tutorial=${g.walkthrough!.slice(i + 1)}`;
  })();
  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs"><Link to="/" aria-label="Home"><Back /></Link><Link to="/">Home</Link><span>/</span><span aria-current="page">{g.title}</span></nav>
      <div className="hero__text"><span className="eyebrow">Guided setup</span><h1 className="h1 h1--sm">{g.title}</h1><p className="lede">{g.intro}</p></div>
      <div className="row row--wrap" style={{ gap: 10 }}>
        {walkthrough && <a className="btn btn--primary" href={walkthrough} target="_blank" rel="noopener noreferrer">Open the guided setup in Cloud Shell</a>}
        {stepsFor.includes(g.cloud) && <Link className="btn btn--secondary" to={stepsLink(g.cloud)}>Step by step: console, command line or Infrastructure Manager</Link>}
      </div>
      {r.answered.length > 0 && <ol className="list" aria-label="Your answers" style={{ margin: 0 }}>{r.answered.map((a, i) => (
        <li key={a.question.id} className="li" style={{ alignItems: 'baseline' }}><span className="muted">{a.question.ask}</span><b>{a.option.label}</b>
          <Link to={setupLink(g.cloud, kept.slice(0, i))} className="small">Change</Link></li>))}</ol>}
      {r.question && <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 12 }} aria-labelledby="h-q">
        <h2 id="h-q" className="card__title" style={{ fontSize: 20 }}>{r.question.ask}</h2>
        {r.question.help && <p className="small muted" style={{ margin: 0 }}>{r.question.help}</p>}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>{r.question.options.map((o, i) => (
          <Link key={o.label} to={setupLink(g.cloud, [...kept, i])} className="card card--pad row" style={{ gap: 12, color: 'var(--fg)' }}>
            <span className="grow"><b>{o.label}</b>{o.help && <span className="small muted" style={{ display: 'block' }}>{o.help}</span>}</span><span aria-hidden="true">→</span>
          </Link>))}</div>
        {kept.length > 0 && <Link to={setupLink(g.cloud, kept.slice(0, -1))} className="small">Back</Link>}
      </section>}
      {r.question && <AllPlans g={g} />}
      {r.plan && <PlanView g={g} plan={r.plan} byId={byId} />}
      {r.plan && <Link to={setupLink(g.cloud, [])} className="small">Start over</Link>}
    </main>
  );
}

export function Setup() {
  const { cloud } = useParams();
  const data = useAsync(() => Promise.all([loadGuides(), loadPublic()]), []);
  if (data.loading) return <main className="page"><Loading what="the setup guide" /></main>;
  if (data.error) return <main className="page"><Failure what="The setup guide" error={data.error} retry={data.reload} /></main>;
  const [guides, cat] = data.data!;
  const g = CLOUDS.some((c) => c.id === cloud) ? guides.guides[cloud as Cloud] : undefined;
  if (!g) return <main className="page"><h1 className="h1">No setup guide for {cloud}</h1><Link to="/">Go home</Link></main>;
  return <Guided g={g} templates={cat.templates} repo={cat.source.repo} />;
}

