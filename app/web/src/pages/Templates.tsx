import { useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { api } from '../api';
import { CLOUDS, TIER, formatsLabel, kindLabel, kindName, kindRank, type Tier } from '../catalog';
import { Chevron, Failure, Hero, Loading, TierChip, useAsync } from '../ui';

export function Templates() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const cloud = sp.get('cloud') ?? 'all';
  const [scope, setScope] = useState('');
  const [fmt, setFmt] = useState('');
  const [tier, setTier] = useState('');
  const [q, setQ] = useState('');
  const cat = useAsync(() => api.catalog(), []);
  const entries = cat.data?.entries ?? [];
  const scopes = useMemo(() => [...new Set(entries.map((e) => e.scope))].sort(), [entries]);
  const fmts = useMemo(() => [...new Set(entries.flatMap((e) => e.formats.map((f) => kindLabel(f.kind))))].sort(), [entries]);
  const shown = entries.filter((e) => (cloud === 'all' || e.cloud === cloud) && (!scope || e.scope === scope) && (!fmt || e.formats.some((f) => kindLabel(f.kind) === fmt))
    && (!tier || e.tier === tier) && (!q || `${e.title} ${e.summary} ${e.id}`.toLowerCase().includes(q.toLowerCase())))
    .sort((a, b) => a.cloud.localeCompare(b.cloud) || kindRank(a.category) - kindRank(b.category));
  const count = (c: string) => entries.filter((e) => e.cloud === c).length;
  return (
    <main className="page">
      <Hero eyebrow={cat.data ? `Templates · ${entries.length} across ${CLOUDS.length} clouds` : 'Templates'} title="Every template, and how well each one is proven" />
      {cat.loading ? <Loading what="the catalog" /> : cat.error ? <Failure what="The catalog" error={cat.error} retry={cat.reload} /> : <>
        <div className="row row--wrap" style={{ gap: 12 }}>
          <div role="tablist" aria-label="Cloud" className="seg">
            <button role="tab" aria-selected={cloud === 'all'} onClick={() => setSp({})}>All <span className="mono muted">{entries.length}</span></button>
            {CLOUDS.map((c) => <button key={c.id} role="tab" aria-selected={cloud === c.id} onClick={() => setSp({ cloud: c.id })}>{c.label} <span className="mono">{count(c.id)}</span></button>)}
            <button role="tab" aria-selected={cloud === 'oci'} onClick={() => setSp({ cloud: 'oci' })}>OCI <span>none yet</span></button>
          </div>
          <label className="row small muted">Scope <select className="select" value={scope} onChange={(e) => setScope(e.target.value)}><option value="">Any scope</option>{scopes.map((s) => <option key={s}>{s}</option>)}</select></label>
          <label className="row small muted">Format <select className="select" value={fmt} onChange={(e) => setFmt(e.target.value)}><option value="">Any format</option>{fmts.map((s) => <option key={s}>{s}</option>)}</select></label>
          <label className="row small muted">Evidence <select className="select" value={tier} onChange={(e) => setTier(e.target.value)}><option value="">Any tier</option>{(Object.keys(TIER) as Tier[]).map((t) => <option key={t} value={t}>{TIER[t].label}</option>)}</select></label>
          <label className="search" style={{ marginLeft: 'auto', width: 280 }}><span className="sr">Search templates</span>
            <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><circle cx="7" cy="7" r="5" fill="none" stroke="#A09B9E" strokeWidth="1.5" /><path d="M11 11l3.5 3.5" stroke="#A09B9E" strokeWidth="1.5" strokeLinecap="round" /></svg>
            <input type="search" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        </div>
        <section className="card" aria-label="Templates" style={{ overflow: 'hidden' }}>
          {cloud === 'oci' ? <div className="empty">There is no OCI template yet. OCI logs reach Abstract through a syslog or HTTP collector until a native path ships.</div>
            : !shown.length ? <div className="empty">No template matches these filters.</div> : (
            <table className="tbl">
              <thead><tr><th>Template</th><th>Cloud</th><th>Kind</th><th>Scope</th><th>Formats</th><th>Evidence</th><th aria-label="Open" /></tr></thead>
              <tbody>{shown.map((e) => (
                <tr key={e.id} onClick={() => nav(`/templates/${e.id}`)}>
                  <td style={{ maxWidth: 520 }}><Link to={`/templates/${e.id}`} className="name">{e.title}</Link><div className="sub" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{e.summary}</div></td>
                  <td className="mono small" style={{ fontWeight: 700, letterSpacing: 1 }}>{e.cloud === 'gcp' ? 'GCP' : e.cloud.toUpperCase()}</td>
                  <td><span className="chip">{kindName(e.category)}</span></td>
                  <td>{e.scope}</td>
                  <td className="mono small" style={{ color: 'var(--fg-3)' }}>{formatsLabel(e)}</td>
                  <td><TierChip tier={e.tier} /></td>
                  <td><Chevron /></td>
                </tr>))}</tbody>
            </table>
          )}
          <div className="row small muted" style={{ padding: '10px 16px', boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.06)', flexWrap: 'wrap' }}>
            <span>Showing <span className="mono">{shown.length}</span> of <span className="mono">{entries.length}</span></span>
            {cat.data!.held.map((h) => <span key={h.path} className="tag tag--yellow" style={{ height: 'auto', padding: '3px 10px', fontWeight: 400 }}>Held back: <span className="mono" style={{ margin: '0 4px' }}>{h.path.split('/').pop()}</span> — {h.reason.split(/(?<=\.)\s/)[0]}</span>)}
          </div>
        </section>
        <div className="legend">{(Object.keys(TIER) as Tier[]).filter((t) => t !== 'cited').map((t) => <span key={t}><i style={{ background: TIER[t].dot }} /><b>{TIER[t].label}</b> {TIER[t].means}</span>)}</div>
      </>}
    </main>
  );
}
