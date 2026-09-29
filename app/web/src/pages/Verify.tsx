import { useState } from 'react';
import { Link, useParams } from 'react-router';
import { api, type CheckResult } from '../api';
import { plan, verifySh } from '../bundle';
import { saveBlob } from '../download';
import { Back, Failure, Hero, Loading, useAsync, when } from '../ui';

const LOOK: Record<CheckResult['status'] | 'unread', { label: string; tag: string; ring: string; fg: string }> = {
  passed: { label: 'Passed', tag: 'tag--green', ring: 'none', fg: '#000' },
  failed: { label: 'Failed', tag: 'tag--red', ring: 'inset 0 0 0 1.5px #F65C5C', fg: '#F65C5C' },
  running: { label: 'Running', tag: 'tag--blue', ring: 'inset 0 0 0 1.5px #009EFC', fg: '#50BEFF' },
  not_started: { label: 'Not started', tag: 'tag--gray', ring: 'inset 0 0 0 1.5px #454344', fg: '#A09B9E' },
  skipped: { label: 'Skipped', tag: 'tag--gray', ring: 'inset 0 0 0 1.5px #454344', fg: '#A09B9E' },
  unread: { label: 'Not connected', tag: 'tag--gray', ring: 'inset 0 0 0 1.5px #454344', fg: '#A09B9E' },
};

export function Verify() {
  const { id } = useParams();
  const cat = useAsync(() => api.catalog(), []);
  const b = useAsync(() => api.bundle(id!), [id]);
  const [out, setOut] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (cat.loading || b.loading) return <main className="page"><Loading what="checks" /></main>;
  if (cat.error || b.error) return <main className="page"><Failure what={cat.error ? 'The catalog' : 'The bundle'} error={cat.error ?? b.error} retry={cat.error ? cat.reload : b.reload} /></main>;
  const bundle = b.data!;
  const results = bundle.verify?.results ?? [];
  const passed = results.filter((r) => r.status === 'passed').length;
  const submit = async () => { setBusy(true); setErr(null); try { b.set(await api.verify(bundle.id, out)); setOut(''); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } };
  const getScript = () => saveBlob(new Blob([verifySh(plan(bundle, cat.data!), bundle)], { type: 'text/x-shellscript' }), 'verify.sh');
  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs"><Link to={`/bundles/${bundle.id}`} aria-label="Back to the bundle"><Back /></Link><Link to="/bundles">Bundles</Link><span>/</span><Link to={`/bundles/${bundle.id}`}>{bundle.name}</Link><span>/</span><span aria-current="page">Verify</span></nav>
      <Hero eyebrow={bundle.verify ? `Checked ${when(bundle.verify.at)} by ${bundle.verify.by}` : 'Not checked yet'} title="Is data arriving?"
        lede={results.length ? <><span style={{ color: 'var(--fg)' }}>{passed} of {results.length} checks passed.</span> A check that could not run is named, and is not the same as nothing arriving.</> : 'Run verify.sh where you deployed, then paste what it printed below.'}
        actions={<button className="btn btn--secondary" onClick={getScript}>Download verify.sh</button>} />
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 460px', alignItems: 'start' }}>
        <section className="card" aria-label="Checks" style={{ overflow: 'hidden' }}>
          {[...results.map((r) => ({ ...r, source: 'From verify.sh' as const })), { check: 'Events are arriving in Abstract', status: 'unread' as const, detail: 'This site does not read Abstract yet. Check the integration’s status in Abstract itself.', source: 'From Abstract' as const }].map((r, i) => { const l = LOOK[r.status]; return (
            <div key={i} style={{ display: 'grid', gridTemplateColumns: '28px minmax(0, 1fr) 130px', gap: 14, padding: '16px 20px', boxShadow: 'inset 0 -1px 0 rgba(255,255,255,0.05)', background: r.status === 'failed' ? 'rgba(232,73,73,0.05)' : undefined }}>
              <span className="mono" style={{ width: 22, height: 22, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, fontWeight: 700, background: r.status === 'passed' ? '#0AB16B' : 'transparent', color: l.fg, boxShadow: l.ring }}>{i + 1}</span>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0 }}><b style={{ fontSize: 15 }}>{r.check}</b><span className="mono small" style={{ color: 'var(--fg-3)', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{r.detail}</span></div>
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 6 }}><span className={`tag ${l.tag}`}>{l.label}</span><span className="small muted" style={{ fontSize: 11, padding: '1px 6px', borderRadius: 4, boxShadow: 'inset 0 0 0 1px rgba(255,255,255,0.12)' }}>{r.source}</span></div>
            </div>); })}
        </section>
        <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="field"><label htmlFor="out">Paste verify.sh output</label>
            <textarea id="out" className="textarea" placeholder={'{"check":"…","status":"passed","detail":"…"}'} value={out} onChange={(e) => setOut(e.target.value)} />
            <span className="help">Only lines that are check results are kept. The output is stored with the bundle, so leave out anything you would not share with your team.</span></div>
          {err && <Failure what="That output" error={new Error(err)} />}
          <div className="row"><button className="btn btn--primary" disabled={!out.trim() || busy} onClick={submit}>{busy ? 'Reading…' : 'Record results'}</button></div>
        </section>
      </div>
    </main>
  );
}
