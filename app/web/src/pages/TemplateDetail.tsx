import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api';
import { type Catalog, type Entry, type Format, defaultText, kindLabel, recommended } from '../catalog';
import { downloadTemplate } from '../download';
import { Back, CloudBadge, Failure, Loading, Never, Square, TierChip, useAsync } from '../ui';

type Tab = 'overview' | 'permissions' | 'deploy' | 'parameters' | 'verify' | 'troubleshoot' | 'sources';

function Formats({ e, cat }: { e: Entry; cat: Catalog }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const get = async (f: Format) => {
    setBusy(f.path); setErr(null);
    try { await downloadTemplate(e, f, cat); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(null); }
  };
  return (
    <div className="list">
      {e.formats.map((f) => (
        <div key={f.path + f.kind} className="card row" style={{ padding: '12px 14px', boxShadow: f.recommended ? 'inset 0 0 0 1px rgba(255,77,135,0.55)' : undefined }}>
          <div className="grow" style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 2 }}>
            <span className="row" style={{ gap: 8, fontWeight: 700 }}>{f.label}{f.recommended && <span className="label-rec">Recommended</span>}{f.target_scope && <span className="chip">{f.target_scope}</span>}</span>
            <span className="mono small muted" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.path}{f.files.length > 1 ? ` · ${f.files.length} files` : ''}</span>
          </div>
          <TierChip tier={f.tier} />
          <button className="btn btn--secondary btn--sm" disabled={busy === f.path} onClick={() => get(f)}>{busy === f.path ? 'Preparing…' : 'Download'}</button>
        </div>
      ))}
      {err && <Failure what="The files" error={new Error(err)} />}
    </div>
  );
}

function Params({ f }: { f: Format }) {
  if (!f.parameters.length) return <p className="muted">This format declares no parameters.</p>;
  return (
    <table className="tbl" style={{ cursor: 'default' }}>
      <thead><tr><th>Parameter</th><th>Type</th><th>Default</th><th>Description</th></tr></thead>
      <tbody>{f.parameters.map((p) => (
        <tr key={p.name} style={{ cursor: 'default' }}>
          <td className="mono small" style={{ whiteSpace: 'nowrap' }}>{p.name}{p.required && <span style={{ color: 'var(--amber-text)' }}> required</span>}{p.secret && <span className="chip" style={{ marginLeft: 6 }}>secret · asked at deploy</span>}</td>
          <td className="mono small muted">{p.type}</td>
          <td className="mono small">{p.secret ? '—' : p.default_is_expression ? <span className="muted">computed</span> : defaultText(p) || <span className="muted">none</span>}</td>
          <td className="small muted">{p.description}{p.allowed?.length ? <div className="mono">One of: {p.allowed.map(String).join(', ')}</div> : null}</td>
        </tr>))}</tbody>
    </table>
  );
}

function DownloadButton({ e, f, cat }: { e: Entry; f: Format; cat: Catalog }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const get = async () => { setBusy(true); setErr(null); try { await downloadTemplate(e, f, cat); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); } };
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 6 }}>
      <button className="btn btn--primary" disabled={busy} onClick={get}>{busy ? 'Preparing…' : `Download ${kindLabel(f.kind)}`}</button>
      {err ? <span className="small" style={{ color: 'var(--red-text)' }}>{err}</span> : <span className="small muted">A zip with the template, what it needs and a README</span>}
    </div>
  );
}

export function TemplateDetail() {
  const { id } = useParams();
  const [tab, setTab] = useState<Tab>('overview');
  const cat = useAsync(() => api.catalog(), []);
  if (cat.loading) return <main className="page"><Loading what="the template" /></main>;
  if (cat.error) return <main className="page"><Failure what="The catalog" error={cat.error} retry={cat.reload} /></main>;
  const e = cat.data!.entries.find((x) => x.id === id);
  if (!e) return <main className="page"><h1 className="h1">No template called {id}</h1><Link to="/templates">All templates</Link></main>;
  const rec = recommended(e);
  const tabs: [Tab, string, number | null][] = [
    ['overview', 'Overview', null], ['permissions', 'Permissions', e.permissions?.length ?? 0], ['deploy', 'Deploy', e.formats.length],
    ['parameters', 'Parameters', rec.parameters.length], ['verify', 'Verify', e.verification?.length ?? 0],
    ...(e.troubleshooting?.length ? [['troubleshoot', 'Troubleshoot', e.troubleshooting.length] as [Tab, string, number]] : []),
    ['sources', 'Sources', e.sources.length],
  ];
  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs">
        <Link to="/templates" aria-label="Back to templates"><Back /></Link><Link to="/templates">Templates</Link><span>/</span>
        <Link to={`/templates?cloud=${e.cloud}`}>{e.cloud === 'gcp' ? 'Google Cloud' : e.cloud === 'aws' ? 'AWS' : 'Azure'}</Link><span>/</span><span aria-current="page">{e.title}</span>
      </nav>
      <div className="hero" style={{ alignItems: 'flex-start' }}>
        <div className="hero__text">
          <h1 className="h1 h1--sm">{e.title}</h1>
          <div className="row row--wrap" style={{ gap: 8 }}>
            <CloudBadge cloud={e.cloud} /><span className="chip">{e.scope}</span>{e.transport !== 'none' && <span className="chip">{e.transport}</span>}<TierChip tier={e.tier} />
            <span className="small muted">{e.tier_evidence}</span>
          </div>
        </div>
        <div className="row" style={{ flexShrink: 0 }}>
          <DownloadButton e={e} f={rec} cat={cat.data!} />
        </div>
      </div>
      <div role="tablist" aria-label="Template sections" className="tabs">
        {tabs.map(([k, label, n]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}{n !== null && <span className="mono small">{n}</span>}</button>)}
      </div>
      {tab === 'overview' && (
        <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1.1fr) minmax(0, 1fr)' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}><h2 className="section-label">What it does</h2><p style={{ fontSize: 15, lineHeight: '22px' }}>{e.summary}</p></section>
            {(e.when_to_use || e.when_not_to_use) && <div className="grid g2">
              {e.when_to_use && <div className="card card--pad" style={{ padding: 14 }}><b className="small" style={{ color: 'var(--green-text)', fontSize: 13 }}>Use it when</b><p className="small" style={{ color: 'var(--fg-3)', marginTop: 6, fontSize: 13, lineHeight: '19px' }}>{e.when_to_use}</p></div>}
              {e.when_not_to_use && <div className="card card--pad" style={{ padding: 14 }}><b className="small muted" style={{ fontSize: 13 }}>Use something else when</b><p className="small" style={{ color: 'var(--fg-3)', marginTop: 6, fontSize: 13, lineHeight: '19px' }}>{e.when_not_to_use}</p></div>}
            </div>}
            {e.decisions?.map((d) => (
              <div key={d.question} className="callout callout--info"><strong>Decide first: {d.question}</strong><span className="small" style={{ color: '#DDEFFC' }}>{d.why}</span>
                <ul className="list" style={{ gap: 4 }}>{d.options.map((o) => <li key={o.value} className="small" style={{ color: '#DDEFFC' }}><b>{o.value}</b>{o.note ? ` — ${o.note}` : ''}</li>)}</ul></div>
            ))}
            {e.cost && <section style={{ display: 'flex', flexDirection: 'column', gap: 6 }}><h2 className="section-label">Cost</h2><p className="small" style={{ color: 'var(--fg-3)', fontSize: 13, lineHeight: '19px' }}>{e.cost}</p></section>}
            {e.prerequisites?.length ? <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}><h2 className="section-label">Before you start</h2><ul className="list">{e.prerequisites.map((p) => <li key={p} className="li"><Square />{p}</li>)}</ul></section> : null}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}><h2 className="card__title" style={{ fontSize: 15 }}>What it creates</h2>
              {e.creates?.length ? <ul className="list">{e.creates.map((c) => <li key={c} className="li"><Square /><span style={{ color: 'var(--fg)' }}>{c}</span></li>)}</ul> : <p className="small muted">Not recorded for this template yet. Read the template before deploying it.</p>}</section>
            <section className="card card--well card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}><h2 className="card__title" style={{ fontSize: 15 }}>What it never touches</h2>
              {e.never_touches?.length ? <ul className="list">{e.never_touches.map((c) => <li key={c} className="li"><Never />{c}</li>)}</ul> : <p className="small muted">Not recorded for this template yet. Read the template before deploying it.</p>}</section>
          </div>
        </div>
      )}
      {tab === 'permissions' && (e.permissions?.length ? (
        <section className="card"><table className="tbl"><thead><tr><th>Who</th><th>Role</th><th>Scope</th><th>Why</th></tr></thead>
          <tbody>{e.permissions.map((p, i) => <tr key={i} style={{ cursor: 'default' }}><td>{p.who}</td><td style={{ fontWeight: 600 }}>{p.role}</td><td className="mono small">{p.scope}</td><td className="small muted">{p.why}</td></tr>)}</tbody></table></section>
      ) : <p className="muted">No permissions are recorded for this template yet.</p>)}
      {tab === 'deploy' && <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)' }}>
        <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}><h2 className="section-label">Formats · {e.formats.length}</h2><Formats e={e} cat={cat.data!} /></section>
        <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <h2 className="section-label">How to deploy it</h2>
          {e.deploy_command ? <pre className="code">{e.deploy_command.trim()}</pre> : <p className="muted small">This template records no deploy command. Deploy the {kindLabel(rec.kind)} file with your usual tooling; the Parameters tab lists what it needs.</p>}
          {rec.parameters.some((p) => p.required && !p.secret) && <div className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}><b style={{ fontSize: 13 }}>You must supply</b>
            <ul className="list" style={{ gap: 4 }}>{rec.parameters.filter((p) => p.required && !p.secret).map((p) => <li key={p.name} className="small"><span className="mono">{p.name}</span> <span className="muted">{p.description.split(/(?<=\.)\s/)[0]}</span></li>)}</ul></div>}
          {rec.parameters.some((p) => p.secret) && <div className="callout callout--info"><strong>Secrets are set at deploy time</strong><span className="small" style={{ color: '#DDEFFC' }}>Never put these in a parameter file you commit: {rec.parameters.filter((p) => p.secret).map((p) => p.name).join(', ')}.</span></div>}
        </section>
      </div>}
      {tab === 'parameters' && <section className="card"><div className="card__hd"><h2 className="card__title">{rec.label} parameters</h2><span className="small muted">Secrets are never entered here; the CLI asks for them at deploy time.</span></div><Params f={rec} /></section>}
      {tab === 'verify' && (e.verification?.length ? <div className="list">{e.verification.map((v) => (
        <div key={v.check} className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}><b>{v.check}</b>{v.command && <pre className="code">{v.command}</pre>}{v.healthy && <span className="small muted">Healthy: {v.healthy}</span>}</div>))}</div>
        : <p className="muted">No verification checks are recorded for this template yet.</p>)}
      {tab === 'troubleshoot' && <div className="list">{e.troubleshooting!.map((t, i) => <div key={i} className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}><b>{t.symptom}</b>{t.cause && <span className="small muted">Cause: {t.cause}</span>}{t.fix && <span className="small" style={{ color: 'var(--fg-3)' }}>Fix: {t.fix}</span>}</div>)}</div>}
      {tab === 'sources' && <section className="card card--pad"><p className="small muted" style={{ marginBottom: 10 }}>Every fact on this page comes from these files in {cat.data!.source.repo} @ <span className="mono">{cat.data!.source.commit}</span>.</p><ul className="list">{e.sources.map((s) => <li key={s} className="mono small">{s}</li>)}</ul></section>}
    </main>
  );
}
