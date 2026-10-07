import { type ReactNode, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api';
import type { Me } from '../auth';
import { type Template, type VerifyStep, cloudName, launchStackUrl, loadPublic, roleName } from '../catalog';
import { config } from '../config';
import { loadGuides, pathToPlan, plansUsing, setupLink } from '../guides';
import { Back, CloudBadge, Failure, Loading, Never, Square, useAsync } from '../ui';

type Tab = 'overview' | 'parameters' | 'permissions' | 'verify' | 'outputs' | 'internal';
const REGIONS = ['us-east-1', 'us-east-2', 'us-west-2', 'ca-central-1', 'eu-west-1', 'eu-west-2', 'eu-central-1', 'ap-southeast-1', 'ap-southeast-2', 'ap-northeast-1'];

function Deploy({ t }: { t: Template }) {
  const [region, setRegion] = useState('us-east-1');
  const bucket = config()?.launchBucketUrl;
  return (
    <section className="card card--pad deploy" aria-labelledby="h-deploy">
      <h2 id="h-deploy" className="card__title">Deploy</h2>
      {t.links.deploy_to_azure && <a className="btn btn--primary btn--lg" href={t.links.deploy_to_azure} target="_blank" rel="noopener noreferrer">Deploy to Azure</a>}
      {t.launch_stack_key && bucket && <>
        <label className="row small muted">Region <select className="select" value={region} onChange={(x) => setRegion(x.target.value)}>{REGIONS.map((r) => <option key={r}>{r}</option>)}</select></label>
        <a className="btn btn--primary btn--lg" href={launchStackUrl(bucket, t.launch_stack_key, region, t.id)} target="_blank" rel="noopener noreferrer">Launch Stack</a>
      </>}
      {t.links.cloud_shell && <a className="btn btn--primary btn--lg" href={t.links.cloud_shell} target="_blank" rel="noopener noreferrer">Open in Cloud Shell</a>}
      <a className="btn btn--secondary" href={`/catalog/${t.zip.path}`} download={`${t.id}.zip`}>Download (.zip, {Math.max(1, Math.round(t.zip.size / 1024))} KB)</a>
      {t.formats.includes('script') && <p className="small muted">Or unzip it and run <span className="mono">./deploy.sh</span> in the template folder.</p>}
      <a className="small" href={t.links.repo} target="_blank" rel="noopener noreferrer" style={{ fontWeight: 600 }}>View the files on GitHub</a>
      <Link className="small" to={`/setup/${t.cloud}`}>Not sure this is the right template?</Link>
      <dl className="facts"><dt>Scope</dt><dd>{t.scope}</dd><dt>You supply</dt><dd>{((n) => `${n} required value${n === 1 ? '' : 's'}`)(t.parameters.filter((p) => p.required).length)}</dd></dl>
    </section>
  );
}

function List({ title, items, icon, well }: { title: string; items?: string[]; icon: ReactNode; well?: boolean }) {
  return (
    <section className={`card card--pad${well ? ' card--well' : ''}`} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <h2 className="card__title" style={{ fontSize: 15 }}>{title}</h2>
      {items?.length ? <ul className="list">{items.map((c) => <li key={c} className="li">{icon}<span style={{ color: 'var(--fg)' }}>{c}</span></li>)}</ul> : <p className="small muted">None.</p>}
    </section>
  );
}

const verifyRow = (v: VerifyStep, i: number) => typeof v === 'string'
  ? <pre key={i} className="code">{v}</pre>
  : <div key={i} className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}><b>{v.check}</b>{v.command && <pre className="code">{v.command}</pre>}{v.healthy && <span className="small muted">Healthy when: {v.healthy}</span>}</div>;

function Internal({ id }: { id: string }) {
  const s = useAsync(() => api.staff(), []);
  if (s.loading) return <Loading what="staff notes" />;
  if (s.error) return <Failure what="Staff notes" error={s.error} retry={s.reload} />;
  const x = s.data!.templates[id];
  if (!x) return <p className="muted">No staff record for this template.</p>;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <p>Live test: <b>{x.live_test === 'canary' ? 'Canary (deployed and torn down in a test account)' : 'Static checks only'}</b></p>
      {x.lint_skip.length ? <section className="card"><table className="tbl"><thead><tr><th>Waived check</th><th>Reason</th></tr></thead>
        <tbody>{x.lint_skip.map((w) => <tr key={w.check} style={{ cursor: 'default' }}><td className="mono small">{w.check}</td><td className="small muted">{w.reason}</td></tr>)}</tbody></table></section> : <p className="small muted">No lint waivers.</p>}
      {x.notes.length ? <ul className="list">{x.notes.map((n) => <li key={n} className="li"><Link to={`/notes?path=${encodeURIComponent(n)}`} className="mono small">{n}</Link></li>)}</ul> : <p className="small muted">No internal notes name this template.</p>}
    </div>
  );
}

/** The guided plans that deploy this template, each linked with the answers that lead to it. */
function UsedIn({ id }: { id: string }) {
  const g = useAsync(() => loadGuides(), []);
  if (g.loading || g.error) return null;   // the template page stands on its own without the guides
  const uses = plansUsing(g.data!.guides, id);
  if (!uses.length) return null;
  return (
    <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }} aria-labelledby="h-used">
      <h2 id="h-used" className="card__title" style={{ fontSize: 15 }}>Used in these plans</h2>
      <ul className="list">{uses.map(({ cloud, plan }) => {
        const path = pathToPlan(g.data!.guides[cloud]!, plan.id);
        return <li key={`${cloud}${plan.id}`} className="li"><Square />{path ? <Link to={setupLink(cloud, path)}>{plan.title}</Link> : plan.title}</li>;
      })}</ul>
    </section>
  );
}

function Detail({ t, me }: { t: Template; me: Me | null }) {
  const [tab, setTab] = useState<Tab>('overview');
  const tabs: [Tab, string][] = [['overview', 'Overview'], ['parameters', 'Parameters'], ['permissions', 'Permissions'], ['verify', 'Verify'], ['outputs', 'Outputs'], ...(me ? [['internal', 'Internal'] as [Tab, string]] : [])];
  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs">
        <Link to="/templates" aria-label="Back to templates"><Back /></Link><Link to="/templates">Templates</Link><span>/</span>
        <Link to={`/templates?cloud=${t.cloud}`}>{cloudName(t.cloud)}</Link><span>/</span><span aria-current="page">{t.title}</span>
      </nav>
      <div className="hero__text">
        <h1 className="h1 h1--sm">{t.title}</h1>
        <div className="row row--wrap" style={{ gap: 8 }}><CloudBadge cloud={t.cloud} /><span className="chip">{roleName(t.role)}</span><span className="chip">{t.scope}</span></div>
        <p className="lede">{t.summary}</p>
      </div>
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 360px', alignItems: 'start' }}>
        {t.diagram ? <div className="card diagram"><img src={`/catalog/${t.diagram}`} alt={`How ${t.title} fits together`} /></div>
          : <div className="card diagram diagram--empty"><span className="muted small">No diagram yet</span></div>}
        <Deploy t={t} />
      </div>
      <div className="grid g2"><List title="Creates" items={t.creates} icon={<Square />} /><List title="Never touches" items={t.never_touches} icon={<Never />} well /></div>
      <UsedIn id={t.id} />
      <div role="tablist" aria-label="Details" className="tabs">
        {tabs.map(([k, label]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}</button>)}
      </div>
      {tab === 'overview' && <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {t.when_to_use && <p><b>When to use it.</b> {t.when_to_use}</p>}
        {t.when_not_to_use && <p className="muted"><b>Not for:</b> {t.when_not_to_use}</p>}
        {t.cost && <p><b>Cost.</b> {t.cost}</p>}
        {t.prerequisites?.length ? <section><h2 className="section-label" style={{ marginBottom: 8 }}>Before you start</h2><ul className="list">{t.prerequisites.map((p) => <li key={p} className="li"><Square />{p}</li>)}</ul></section> : null}
        {t.depends_on?.length ? <p className="small">Deploy first: {t.depends_on.map((d, i) => <span key={d}>{i ? ', ' : ''}<Link to={`/templates/${d}`} className="mono">{d}</Link></span>)}</p> : null}
      </div>}
      {tab === 'parameters' && <section className="card"><table className="tbl" style={{ cursor: 'default' }}>
        <thead><tr><th>Parameter</th><th>Default</th><th>Description</th></tr></thead>
        <tbody>{[...t.parameters].sort((a, b) => Number(b.required) - Number(a.required)).map((p) => (
          <tr key={p.name} style={{ cursor: 'default' }}>
            <td className="mono small" style={{ whiteSpace: 'nowrap' }}>{p.name}{p.required && <span style={{ color: 'var(--amber-text)' }}> required</span>}{p.secret && <span className="chip" style={{ marginLeft: 6 }}>secret</span>}</td>
            <td className="mono small">{p.secret || p.default === null || p.default === undefined ? <span className="muted">none</span> : typeof p.default === 'object' ? JSON.stringify(p.default) : String(p.default)}</td>
            <td className="small muted">{p.description}{p.find_it && <div>Find it: <span className="mono">{p.find_it}</span></div>}</td>
          </tr>))}</tbody></table></section>}
      {tab === 'permissions' && <section className="card"><table className="tbl"><thead><tr><th>Role</th><th>Where</th><th>Why</th></tr></thead>
        <tbody>{t.permissions.map((p, i) => <tr key={i} style={{ cursor: 'default' }}><td style={{ fontWeight: 600 }}>{p.role}</td><td className="small">{p.where}</td><td className="small muted">{p.why}</td></tr>)}</tbody></table></section>}
      {tab === 'verify' && (t.verify?.length ? <div className="list">{t.verify.map(verifyRow)}</div> : <p className="muted">This template has no verify steps yet.</p>)}
      {tab === 'outputs' && <ul className="list">{t.outputs.map((o) => <li key={o} className="li mono small">{o}</li>)}</ul>}
      {tab === 'internal' && me && <Internal id={t.id} />}
    </main>
  );
}

export function TemplateDetail({ me }: { me: Me | null }) {
  const { id } = useParams();
  const cat = useAsync(() => loadPublic(), []);
  if (cat.loading) return <main className="page"><Loading what="the template" /></main>;
  if (cat.error) return <main className="page"><Failure what="The templates" error={cat.error} retry={cat.reload} /></main>;
  const t = cat.data!.templates.find((x) => x.id === id);
  if (!t) return <main className="page"><h1 className="h1">No template called {id}</h1><Link to="/templates">All templates</Link></main>;
  return <Detail t={t} me={me} />;
}
