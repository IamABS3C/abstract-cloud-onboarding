import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { CLOUDS, ROLES, filterTemplates, loadPublic, roleName } from '../catalog';
import { Chevron, Failure, Hero, Loading, useAsync } from '../ui';

export function Templates() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const cloud = sp.get('cloud') ?? 'all';
  const [role, setRole] = useState('');
  const [q, setQ] = useState('');
  const cat = useAsync(() => loadPublic(), []);
  const all = cat.data?.templates ?? [];
  const shown = filterTemplates(all, { cloud, role, q });
  return (
    <main className="page">
      <Hero eyebrow={`Templates · ${all.length}`} title="Every template, what it builds and what it needs" />
      {cat.loading ? <Loading what="the templates" /> : cat.error ? <Failure what="The templates" error={cat.error} retry={cat.reload} /> : <>
        <div className="row row--wrap" style={{ gap: 12 }}>
          <div role="tablist" aria-label="Cloud" className="seg">
            <button role="tab" aria-selected={cloud === 'all'} onClick={() => setSp({})}>All <span className="mono muted">{all.length}</span></button>
            {CLOUDS.map((c) => <button key={c.id} role="tab" aria-selected={cloud === c.id} onClick={() => setSp({ cloud: c.id })}>{c.label} <span className="mono">{all.filter((t) => t.cloud === c.id).length}</span></button>)}
          </div>
          <label className="row small muted">Kind <select className="select" value={role} onChange={(e) => setRole(e.target.value)}><option value="">Any kind</option>{ROLES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}</select></label>
          <label className="search" style={{ marginLeft: 'auto', width: 280 }}><span className="sr">Search templates</span>
            <input type="search" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        </div>
        {cloud !== 'all' && <Link className="card card--pad row" to={`/setup/${cloud}`} style={{ gap: 14, color: 'var(--fg)' }}>
          <span className="badge">{cloud === 'gcp' ? 'GCP' : cloud.toUpperCase()}</span>
          <span className="grow"><b>Not sure which template, or in what order?</b><span className="small muted" style={{ display: 'block' }}>Answer a few questions and get one plan: every step in order, from checking what you have to cleaning it up.</span></span>
          <span className="btn btn--secondary btn--sm">Set up step by step</span>
        </Link>}
        <section className="card" aria-label="Templates" style={{ overflow: 'hidden' }}>
          {!shown.length ? <div className="empty">No template matches these filters.</div> : (
            <table className="tbl">
              <thead><tr><th>Template</th><th>Cloud</th><th>Kind</th><th>Scope</th><th aria-label="Open" /></tr></thead>
              <tbody>{shown.map((t) => (
                <tr key={t.id} onClick={() => nav(`/templates/${t.id}`)}>
                  <td style={{ maxWidth: 560 }}><Link to={`/templates/${t.id}`} className="name">{t.title}</Link><div className="sub" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.summary}</div></td>
                  <td className="mono small" style={{ fontWeight: 700, letterSpacing: 1 }}>{t.cloud === 'gcp' ? 'GCP' : t.cloud.toUpperCase()}</td>
                  <td><span className="chip">{roleName(t.role)}</span></td>
                  <td>{t.scope}</td>
                  <td><Chevron /></td>
                </tr>))}</tbody>
            </table>
          )}
          <div className="row small muted" style={{ padding: '10px 16px' }}>Showing <span className="mono">{shown.length}</span> of <span className="mono">{all.length}</span></div>
        </section>
      </>}
    </main>
  );
}
