import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api';
import type { Catalog, Guide as G, GuideStep } from '../catalog';
import { SHELL, go } from '../download';
import { Failure, Hero, Loading, Square, useAsync } from '../ui';

function Step({ s, g, cat, open, onToggle }: { s: GuideStep; g: G; cat: Catalog; open: boolean; onToggle: () => void }) {
  const byId = new Map(cat.entries.map((e) => [e.id, e]));
  return (
    <li className={`gstep${open ? ' gstep--open' : ''}`}>
      <button className="gstep__head" aria-expanded={open} onClick={onToggle}>
        <span className="gstep__n mono">{s.n}</span>
        <span className="grow" style={{ display: 'flex', flexDirection: 'column', gap: 2, textAlign: 'left' }}>
          <span className="row" style={{ gap: 8 }}><b style={{ fontSize: 16 }}>{s.title}</b>{s.optional && <span className="chip">optional</span>}</span>
          <span className="small muted" style={{ fontSize: 13 }}>{s.what}</span>
        </span>
        <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" style={{ transform: open ? 'rotate(90deg)' : undefined, transition: 'transform 120ms' }}><path d="M5 3l4 4-4 4" fill="none" stroke="#A09B9E" strokeWidth="1.5" strokeLinecap="round" /></svg>
      </button>
      {open && <div className="gstep__body">
        <p className="small" style={{ color: 'var(--fg-3)', fontSize: 13 }}><b style={{ color: 'var(--fg)' }}>Why. </b>{s.why}</p>
        {s.choices && <ul className="list" style={{ gap: 6 }}>{s.choices.map((c) => <li key={c} className="li"><Square />{c}</li>)}</ul>}
        {s.needs && <table className="tbl" style={{ cursor: 'default' }}><thead><tr><th>Permission</th><th>Where</th><th>For</th></tr></thead>
          <tbody>{s.needs.map((n) => <tr key={n.role} style={{ cursor: 'default' }}><td style={{ fontWeight: 600 }}>{n.role}</td><td className="small">{n.where}</td><td className="small muted">{n.for}</td></tr>)}</tbody></table>}
        {s.creates && <div><h3 className="section-label" style={{ marginBottom: 6 }}>Creates</h3><ul className="list" style={{ gap: 6 }}>{s.creates.map((c) => <li key={c} className="li"><Square />{c}</li>)}</ul></div>}
        {s.manual && <div className="callout callout--warn"><strong>A person must do this part</strong><span className="small" style={{ color: '#F6E2CC' }}>{s.manual}</span></div>}
        {s.note && <p className="small muted">{s.note}</p>}
        <pre className="code">./{g.script} --step {s.n}</pre>
        <p className="small"><b>You should see: </b><span style={{ color: 'var(--fg-3)' }}>{s.verify}</span></p>
        {s.templates?.length ? <p className="small muted">Prefer Terraform? {s.templates.map((t, i) => <span key={t}>{i ? ', ' : ''}<Link to={`/templates/${t}`}>{byId.get(t)?.title ?? t}</Link></span>)}</p> : null}
      </div>}
    </li>
  );
}

function Panel({ cloud, g }: { cloud: 'gcp'; g: G }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const run = async (what: 'shell' | 'download') => {
    setBusy(what); setErr(null); setNote(null);
    const tab = what === 'shell' ? window.open('about:blank', '_blank') : null;
    try {
      const l = await api.guideLinks(cloud);
      if (what === 'download') go(l.download);
      else {
        await navigator.clipboard.writeText(l.shell).catch(() => undefined);
        tab!.location.href = SHELL[cloud].url('');
        setNote(`Command copied. Paste it into Cloud Shell: it opens the walkthrough beside the terminal. The link works for ${Math.round(l.expiresInSeconds / 60)} minutes.`);
      }
    } catch (x) { tab?.close(); setErr((x as Error).message); } finally { setBusy(null); }
  };
  return (
    <section className="card card--pad deploy" aria-label="Start">
      <h2 className="card__title">Start</h2>
      <button className="btn btn--primary btn--lg" disabled={!!busy} onClick={() => run('shell')}>{busy === 'shell' ? 'Opening…' : 'Open in Cloud Shell'}</button>
      <button className="btn btn--tertiary" disabled={!!busy} onClick={() => run('download')}>{busy === 'download' ? 'Preparing…' : 'Download (.zip)'}</button>
      {note && <p className="small" style={{ color: 'var(--fg-3)' }}>{note}</p>}
      {err && <p className="small" style={{ color: 'var(--red-text)' }}>{err}</p>}
      <dl className="facts">
        <dt>Takes</dt><dd>about {g.minutes} minutes</dd>
        <dt>Steps</dt><dd>{g.steps.length}, {g.steps.filter((s) => s.optional).length} optional</dd>
        <dt>Changes</dt><dd>only after you say yes</dd>
      </dl>
      <p className="small muted">Any terminal with gcloud works too: <span className="mono">./{g.script}</span>. Check everything later with <span className="mono">--check</span>.</p>
    </section>
  );
}

export function Guide() {
  const { cloud } = useParams();
  const cat = useAsync(() => api.catalog(), []);
  const [open, setOpen] = useState<number | null>(1);
  if (cat.loading) return <main className="page"><Loading what="the guide" /></main>;
  if (cat.error) return <main className="page"><Failure what="The catalog" error={cat.error} retry={cat.reload} /></main>;
  const g = cat.data!.guides?.[cloud ?? ''];
  if (!g || cloud !== 'gcp') return <main className="page"><h1 className="h1">No guided setup for {cloud}</h1><Link to="/templates">All templates</Link></main>;
  const byId = new Map(cat.data!.entries.map((e) => [e.id, e]));
  return (
    <main className="page" style={{ gap: 20 }}>
      <Hero eyebrow="Guided setup · Google Cloud" title={g.title} lede={g.intro} />
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 360px', alignItems: 'start' }}>
        <ol className="gsteps" aria-label="Steps">{g.steps.map((s) => <Step key={s.n} s={s} g={g} cat={cat.data!} open={open === s.n} onToggle={() => setOpen(open === s.n ? null : s.n)} />)}</ol>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, position: 'sticky', top: 80 }}>
          <Panel cloud="gcp" g={g} />
          {g.more?.length ? <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}><h2 className="card__title" style={{ fontSize: 15 }}>Add later</h2>
            {g.more.map((id) => <Link key={id} to={`/templates/${id}`} className="small" style={{ fontWeight: 600 }}>{byId.get(id)?.title ?? id}</Link>)}</section> : null}
        </div>
      </div>
    </main>
  );
}
