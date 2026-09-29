import { type ReactNode, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api';
import { type Catalog, type Entry, type Format, defaultText, kindLabel, recommended } from '../catalog';
import { SHELL, go, svgDataUrl } from '../download';
import { Back, CloudBadge, Failure, Loading, Never, Square, TierChip, useAsync } from '../ui';

type Tab = 'steps' | 'parameters' | 'permissions' | 'verify' | 'troubleshoot' | 'sources';
const REGIONS = ['us-east-1', 'us-east-2', 'us-west-2', 'ca-central-1', 'eu-west-1', 'eu-west-2', 'eu-central-1', 'ap-southeast-1', 'ap-southeast-2', 'ap-northeast-1'];

function Diagram({ e }: { e: Entry }) {
  const d = useAsync(async () => { if (!e.diagram) return null; const f = (await api.files([e.diagram])).files[0]!; return f.encoding === 'base64' ? `data:image/png;base64,${f.content}` : svgDataUrl(f.content); }, [e.id]);
  if (!e.diagram) return <div className="card diagram diagram--empty"><span className="muted small">Diagram coming</span></div>;
  if (d.loading) return <div className="card diagram diagram--empty"><span className="spinner" /></div>;
  if (d.error || !d.data) return <div className="card diagram diagram--empty"><span className="muted small">The diagram could not be loaded.</span></div>;
  return <div className="card diagram"><img src={d.data} alt={`How ${e.title} fits together`} /></div>;
}

/** The one place a person deploys from: the cloud's own button, its cloud shell, or a download. */
function DeployPanel({ e, f, fi }: { e: Entry; f: Format; fi: number }) {
  const [region, setRegion] = useState('us-east-1');
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const d = e.deploy;
  const run = async (what: 'download' | 'shell' | 'launch') => {
    setBusy(what); setErr(null); setNote(null);
    // Open the tab synchronously so a pop-up blocker does not eat it, then point it once the link exists.
    const tab = what === 'download' ? null : window.open('about:blank', '_blank');
    try {
      const l = await api.links(e.id, fi, region);
      if (what === 'download') go(l.download);
      if (what === 'launch' && l.launchStack) tab!.location.href = l.launchStack;
      if (what === 'shell') {
        await navigator.clipboard.writeText(l.shell).catch(() => undefined);
        tab!.location.href = SHELL[e.cloud].url(region);
        setNote(`Command copied. Paste it into the shell; it fetches this template and opens its folder. The link works for ${Math.round(l.expiresInSeconds / 60)} minutes.`);
      }
    } catch (x) { tab?.close(); setErr((x as Error).message); } finally { setBusy(null); }
  };
  return (
    <section className="card card--pad deploy" aria-labelledby="h-deploy">
      <h2 id="h-deploy" className="card__title">Deploy</h2>
      {e.cloud === 'aws' && <label className="row small muted">Region <select className="select" value={region} onChange={(x) => setRegion(x.target.value)}>{REGIONS.map((r) => <option key={r}>{r}</option>)}</select></label>}
      {d?.azure_portal && <a className="btn btn--primary btn--lg" href={d.azure_portal} target="_blank" rel="noopener noreferrer">Deploy to Azure</a>}
      {d?.launch_stack && f.kind === 'cloudformation' && <button className="btn btn--primary btn--lg" disabled={!!busy} onClick={() => run('launch')}>{busy === 'launch' ? 'Opening…' : 'Launch Stack'}</button>}
      <button className={`btn ${d?.azure_portal || (d?.launch_stack && f.kind === 'cloudformation') ? 'btn--secondary' : 'btn--primary btn--lg'}`} disabled={!!busy} onClick={() => run('shell')}>{busy === 'shell' ? 'Opening…' : SHELL[e.cloud].label}</button>
      <button className="btn btn--tertiary" disabled={!!busy} onClick={() => run('download')}>{busy === 'download' ? 'Preparing…' : `Download ${kindLabel(f.kind)} (.zip)`}</button>
      {note && <p className="small" style={{ color: 'var(--fg-3)' }}>{note}</p>}
      {err && <p className="small" style={{ color: 'var(--red-text)' }}>{err}</p>}
      {e.cloud === 'gcp' && <Link to="/guides/gcp" className="small" style={{ fontWeight: 600 }}>New to this? The guided setup does every step with you</Link>}
      <dl className="facts">
        <dt>Scope</dt><dd>{e.scope}</dd>
        <dt>You supply</dt><dd>{f.parameters.filter((p) => p.required && !p.secret).length} values{f.parameters.some((p) => p.secret) ? ' + secrets at deploy time' : ''}</dd>
        <dt>Evidence</dt><dd><TierChip tier={f.tier} /></dd>
      </dl>
    </section>
  );
}

/** A list that shows four items and folds the rest away, so the page stays short. */
function ShortList({ title, items, icon, well }: { title: string; items?: string[]; icon: ReactNode; well?: boolean }) {
  const [all, setAll] = useState(false);
  const xs = items ?? [];
  return (
    <section className={`card card--pad${well ? ' card--well' : ''}`} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <h2 className="card__title" style={{ fontSize: 15 }}>{title}</h2>
      {xs.length ? <ul className="list">{(all ? xs : xs.slice(0, 4)).map((c) => <li key={c} className="li">{icon}<span style={{ color: 'var(--fg)' }}>{c}</span></li>)}</ul> : <p className="small muted">Not recorded yet.</p>}
      {xs.length > 4 && <button className="btn btn--tertiary btn--sm" style={{ alignSelf: 'flex-start' }} onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show ${xs.length - 4} more`}</button>}
    </section>
  );
}

function Params({ f }: { f: Format }) {
  if (!f.parameters.length) return <p className="muted">No parameters.</p>;
  const sorted = [...f.parameters].sort((a, b) => Number(b.required) - Number(a.required));
  return (
    <table className="tbl" style={{ cursor: 'default' }}>
      <thead><tr><th>Parameter</th><th>Default</th><th>Description</th></tr></thead>
      <tbody>{sorted.map((p) => (
        <tr key={p.name} style={{ cursor: 'default' }}>
          <td className="mono small" style={{ whiteSpace: 'nowrap' }}>{p.name}{p.required && <span style={{ color: 'var(--amber-text)' }}> required</span>}{p.secret && <span className="chip" style={{ marginLeft: 6 }}>secret</span>}</td>
          <td className="mono small">{p.secret ? '—' : p.default_is_expression ? <span className="muted">computed</span> : defaultText(p) || <span className="muted">none</span>}</td>
          <td className="small muted">{p.description}{p.allowed?.length ? <div className="mono">One of: {p.allowed.map(String).join(', ')}</div> : null}</td>
        </tr>))}</tbody>
    </table>
  );
}

function Detail({ e, cat }: { e: Entry; cat: Catalog }) {
  const [tab, setTab] = useState<Tab>('steps');
  const rec = recommended(e);
  const [fi, setFi] = useState(e.formats.indexOf(rec));
  const f = e.formats[fi] ?? rec;
  useEffect(() => { setFi(e.formats.indexOf(recommended(e))); }, [e.id]);
  const tabs: [Tab, string, number | null][] = [
    ['steps', 'Deploy steps', null], ['parameters', 'Parameters', f.parameters.length], ['permissions', 'Permissions', e.permissions?.length ?? 0],
    ['verify', 'Verify', e.verification?.length ?? 0],
    ...(e.troubleshooting?.length ? [['troubleshoot', 'Troubleshoot', e.troubleshooting.length] as [Tab, string, number]] : []),
    ['sources', 'Sources', e.sources.length],
  ];
  const deployable = e.formats.map((x, i) => ({ x, i })).filter(({ x }) => x.zip && x.kind !== 'config' && x.kind !== 'kql');
  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs">
        <Link to="/templates" aria-label="Back to templates"><Back /></Link><Link to="/templates">Templates</Link><span>/</span>
        <Link to={`/templates?cloud=${e.cloud}`}>{e.cloud === 'gcp' ? 'Google Cloud' : e.cloud === 'aws' ? 'AWS' : 'Azure'}</Link><span>/</span><span aria-current="page">{e.title}</span>
      </nav>
      <div className="hero__text">
        <h1 className="h1 h1--sm">{e.title}</h1>
        <div className="row row--wrap" style={{ gap: 8 }}><CloudBadge cloud={e.cloud} /><span className="chip">{e.scope}</span><TierChip tier={e.tier} /></div>
        <p className="lede">{e.summary.split(/(?<=\.)\s/)[0]}</p>
      </div>
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 360px', alignItems: 'start' }}>
        <Diagram e={e} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {deployable.length > 1 && <label className="row small muted">Format <select className="select grow" value={fi} onChange={(x) => setFi(Number(x.target.value))}>{deployable.map(({ x, i }) => <option key={i} value={i}>{x.label}{x.recommended ? ' (recommended)' : ''}</option>)}</select></label>}
          <DeployPanel e={e} f={f} fi={fi} />
        </div>
      </div>
      <div className={e.never_touches?.length ? 'grid g2' : 'grid'}>
        <ShortList title="Creates" items={e.creates} icon={<Square />} />
        {e.never_touches?.length ? <ShortList title="Never touches" items={e.never_touches} icon={<Never />} well /> : null}
      </div>
      <div role="tablist" aria-label="Details" className="tabs">
        {tabs.map(([k, label, n]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}{n !== null && <span className="mono small">{n}</span>}</button>)}
      </div>
      {tab === 'steps' && <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {e.prerequisites?.length ? <section><h2 className="section-label" style={{ marginBottom: 8 }}>Before you start</h2><ul className="list">{e.prerequisites.map((p) => <li key={p} className="li"><Square />{p}</li>)}</ul></section> : null}
        {e.deploy_command ? <pre className="code">{e.deploy_command.trim()}</pre> : <p className="muted small">Deploy the {kindLabel(f.kind)} file with your usual tooling; Parameters lists what it needs.</p>}
        {e.decisions?.map((d) => <details key={d.question} className="card card--pad"><summary style={{ cursor: 'pointer', fontWeight: 600 }}>{d.question}</summary>
          <p className="small muted" style={{ marginTop: 8 }}>{d.why}</p><ul className="list" style={{ gap: 4, marginTop: 8 }}>{d.options.map((o) => <li key={o.value} className="small"><b>{o.value}</b>{o.note ? ` — ${o.note}` : ''}</li>)}</ul></details>)}
      </div>}
      {tab === 'parameters' && <section className="card"><Params f={f} /></section>}
      {tab === 'permissions' && (e.permissions?.length ? (
        <section className="card"><table className="tbl"><thead><tr><th>Who</th><th>Role</th><th>Scope</th><th>Why</th></tr></thead>
          <tbody>{e.permissions.map((p, i) => <tr key={i} style={{ cursor: 'default' }}><td>{p.who}</td><td style={{ fontWeight: 600 }}>{p.role}</td><td className="mono small">{p.scope}</td><td className="small muted">{p.why}</td></tr>)}</tbody></table></section>
      ) : <p className="muted">Not recorded yet.</p>)}
      {tab === 'verify' && (e.verification?.length ? <div className="list">{e.verification.map((v) => (
        <div key={v.check} className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}><b>{v.check}</b>{v.command && <pre className="code">{v.command}</pre>}{v.healthy && <span className="small muted">Healthy: {v.healthy}</span>}</div>))}</div>
        : <p className="muted">Not recorded yet.</p>)}
      {tab === 'troubleshoot' && <div className="list">{e.troubleshooting!.map((t, i) => <details key={i} className="card card--pad"><summary style={{ cursor: 'pointer', fontWeight: 600 }}>{t.symptom}</summary>{t.cause && <p className="small muted" style={{ marginTop: 8 }}>{t.cause}</p>}{t.fix && <p className="small" style={{ color: 'var(--fg-3)', marginTop: 6 }}>Fix: {t.fix}</p>}</details>)}</div>}
      {tab === 'sources' && <section className="card card--pad"><ul className="list">{e.sources.map((s) => <li key={s} className="mono small">{s}</li>)}</ul><p className="small muted" style={{ marginTop: 10 }}>{cat.source.repo} @ <span className="mono">{cat.source.commit}</span></p></section>}
    </main>
  );
}

export function TemplateDetail() {
  const { id } = useParams();
  const cat = useAsync(() => api.catalog(), []);
  if (cat.loading) return <main className="page"><Loading what="the template" /></main>;
  if (cat.error) return <main className="page"><Failure what="The catalog" error={cat.error} retry={cat.reload} /></main>;
  const e = cat.data!.entries.find((x) => x.id === id);
  if (!e) return <main className="page"><h1 className="h1">No template called {id}</h1><Link to="/templates">All templates</Link></main>;
  return <Detail e={e} cat={cat.data!} />;
}
