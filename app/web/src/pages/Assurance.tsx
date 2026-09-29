import { useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api';
import type { Entry } from '../catalog';
import { saveFiles } from '../download';
import { Failure, Hero, Loading, Never, Square, Tick, TierChip, useAsync } from '../ui';

// The three ways to deploy the Sentinel destination, and what each asks of the tenant.
// Every line is from templates/azure/docs/sentinel-destination-assurance.md §2.
const VARIANTS: { id: string; name: string; how: string; identity: string; warn: [string, string]; tone: 'ok' | 'warn' | 'info' }[] = [
  { id: 'azure.sentinel.destination', name: 'Standard', how: 'You create the app registration before deploying', identity: 'No managed identity, before or after', tone: 'ok',
    warn: ['No tenant-wide permission is involved', 'The only Entra object is the app you already made. Nothing in this path can change another app.'] },
  { id: 'azure.sentinel.destination-graph', name: 'Graph', how: 'The template creates the app as the person deploying (CLI only)', identity: 'None; or, with automateSecret, one that owns only this app', tone: 'info',
    warn: ['Least privilege, by ownership', 'With automateSecret the identity holds Application.ReadWrite.OwnedBy and owns only this app. what-if does not preview the Graph resources, and deleting the resource group does not delete the app.'] },
  { id: 'azure.sentinel.destination-with-app', name: 'With app registration', how: 'A deployment script creates the app, as your managed identity', identity: 'Yours, holding Application.ReadWrite.All — still tier-0 afterwards', tone: 'warn',
    warn: ['The provisioning identity is tier-0 while it exists', 'Application.ReadWrite.All can add credentials to any app in the tenant. Keep that identity where only admins can write, and remove its Graph permission after onboarding. For production, Standard avoids it.'] },
];
const MEASURED = [
  'Abstract kept delivering for the 25 minutes watched with Monitoring Metrics Publisher alone, through a DCR redeploy',
  'A table update without retention kept 60 days interactive and 180 days total; redeploys over an Auxiliary table kept it Auxiliary',
  'Of 423 leaf values compared end to end, 390 were byte-identical and 24 more differed only in date or number formatting',
  'The Graph secret writer could not add a secret to an app it did not own (Insufficient privileges)',
  'The stored secret signed in and ingested a row through the DCR (HTTP 204)',
];
const DOC = 'templates/azure/docs/sentinel-destination-assurance.md';

export function Assurance() {
  const cat = useAsync(() => api.catalog(), []);
  const [v, setV] = useState(VARIANTS[0]!.id);
  const [err, setErr] = useState<string | null>(null);
  if (cat.loading) return <main className="page"><Loading what="assurance" /></main>;
  if (cat.error) return <main className="page"><Failure what="The catalog" error={cat.error} retry={cat.reload} /></main>;
  const byId = new Map(cat.data!.entries.map((e) => [e.id, e]));
  const variant = VARIANTS.find((x) => x.id === v)!;
  const e: Entry | undefined = byId.get(v);
  const docs = cat.data!.docs ?? [];
  const getDoc = async (path: string) => { setErr(null); try { await saveFiles((await api.files([path])).files, path); } catch (x) { setErr((x as Error).message); } };
  return (
    <main className="page" style={{ gap: 20 }}>
      <Hero eyebrow="Assurance · Microsoft Sentinel destination" title="What it creates in your workspace, and what it can never change"
        actions={docs.some((d) => d.path === DOC) && <button className="btn btn--primary" onClick={() => getDoc(DOC)}>Download the full review</button>} />
      {err && <Failure what="That document" error={new Error(err)} />}
      <div role="radiogroup" aria-label="Variant" className="grid g3">
        {VARIANTS.filter((x) => byId.has(x.id)).map((x) => (
          <button key={x.id} role="radio" aria-checked={v === x.id} className="choice" style={{ flexDirection: 'column', gap: 6 }} onClick={() => setV(x.id)}>
            <span className="row" style={{ width: '100%' }}><span className="choice__title grow" style={{ fontSize: 15 }}>{x.name}</span><TierChip tier={byId.get(x.id)!.tier} /></span>
            <span className="choice__sub">{x.how}</span>
            <span className="small" style={{ fontWeight: 600, color: x.tone === 'ok' ? 'var(--green-text)' : x.tone === 'warn' ? 'var(--amber-text)' : 'var(--fg)' }}>{x.identity}</span>
          </button>))}
      </div>
      {e && <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr) 420px', alignItems: 'start' }}>
        <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <h2 className="card__title" style={{ fontSize: 15 }}>It creates</h2>
          {e.creates?.length ? <ul className="list">{e.creates.map((c) => <li key={c} className="li"><Square /><span style={{ color: 'var(--fg)' }}>{c}</span></li>)}</ul> : <p className="small muted">Not recorded.</p>}
          {e.permissions?.length ? <><h3 className="section-label" style={{ marginTop: 8 }}>Roles it grants or needs</h3>
            <ul className="list">{e.permissions.map((p, i) => <li key={i} className="li"><Square /><span><b>{p.role}</b> — {p.who}, on {p.scope}</span></li>)}</ul></> : null}
        </section>
        <section className="card card--well card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <h2 className="card__title" style={{ fontSize: 15 }}>It never touches</h2>
          {e.never_touches?.length ? <ul className="list">{e.never_touches.map((c) => <li key={c} className="li"><Never />{c}</li>)}</ul> : <p className="small muted">Not recorded.</p>}
        </section>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <section className="callout callout--ok" aria-labelledby="h-m">
            <div className="row" style={{ justifyContent: 'space-between' }}><h2 id="h-m" style={{ fontSize: 15, fontWeight: 700 }}>Measured, not claimed</h2><span className="small muted">test tenant · Sep 2026</span></div>
            <ul className="list">{MEASURED.map((m) => <li key={m} className="li"><Tick /><span style={{ color: 'var(--fg)' }}>{m}</span></li>)}</ul>
            <span className="small muted">From <span className="mono">{DOC}</span></span>
          </section>
          <section className={`callout ${variant.tone === 'warn' ? 'callout--warn' : 'callout--info'}`}><strong>{variant.warn[0]}</strong><span className="small" style={{ color: 'var(--fg-3)' }}>{variant.warn[1]}</span></section>
          <Link to={`/templates/${e.id}`} className="small" style={{ fontWeight: 600 }}>Open the {variant.name.toLowerCase()} template</Link>
        </div>
      </div>}
      <section className="card" aria-labelledby="h-docs">
        <div className="card__hd"><h2 id="h-docs" className="card__title">Reference documents</h2><span className="small muted">{docs.length} documents from the repo</span></div>
        <div className="grid g3" style={{ padding: 16, gap: 8 }}>{docs.map((d) => (
          <button key={d.path} className="btn btn--tertiary" style={{ justifyContent: 'flex-start', height: 'auto', padding: '8px 10px', whiteSpace: 'normal', textAlign: 'left', flexDirection: 'column', alignItems: 'flex-start', gap: 2 }} onClick={() => getDoc(d.path)}>
            <span style={{ color: 'var(--fg)' }}>{d.title}</span><span className="mono small muted" style={{ fontWeight: 400 }}>{d.path}</span></button>))}</div>
      </section>
    </main>
  );
}
