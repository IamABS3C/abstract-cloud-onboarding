import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { api, type Bundle, type Status } from '../api';
import type { Me } from '../auth';
import { deploySh, plan, zip } from '../bundle';
import type { Catalog } from '../catalog';
import { saveBlob } from '../download';
import { Back, Failure, Loading, Never, StatusTag, useAsync, when } from '../ui';

const STAGES: { key: string; name: string; done: Status[]; now: Status[] }[] = [
  { key: 'built', name: 'Built', done: ['review_pending', 'approved', 'deployed', 'changes_requested'], now: ['draft'] },
  { key: 'review', name: 'Security review', done: ['approved', 'deployed'], now: ['review_pending', 'changes_requested'] },
  { key: 'deploy', name: 'Deploy', done: ['deployed'], now: ['approved'] },
  { key: 'verify', name: 'Verify', done: [], now: ['deployed'] },
];

function Detail({ b, cat, me, onChange }: { b: Bundle; cat: Catalog; me: Me; onChange: (b: Bundle) => void }) {
  const nav = useNavigate();
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState('');
  const [asking, setAsking] = useState(false);
  const [copied, setCopied] = useState(false);
  const p = useMemo(() => { try { return { plan: plan(b, cat) }; } catch (e) { return { error: e as Error }; } }, [b, cat]);
  const own = b.createdBy === me.email;
  const reviewer = (me.groups.includes('security') || me.groups.includes('admin')) && !own;
  const act = async (action: string, n?: string) => {
    setBusy(action); setErr(null);
    try { onChange({ ...(await api.act(b.id, action, n)), events: undefined }); setAsking(false); setNote(''); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  };
  // What was reviewed is what downloads: a bundle saved against older templates is re-saved and re-reviewed first.
  const stale = !b.catalogHash || b.catalogHash !== cat.source.hash;
  const download = async () => {
    if (stale && (b.status === 'approved' || b.status === 'deployed')) { setErr(`The templates changed since this bundle was approved (${b.catalogCommit} → ${cat.source.commit}). Build it again so it is reviewed against what would be downloaded.`); return; }
    setBusy('zip'); setErr(null);
    try { saveBlob(await zip(b, cat, async (paths) => (await api.files(paths)).files), `${b.workspace}-${b.id.slice(0, 8)}.zip`); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  };
  const copy = async () => { try { await navigator.clipboard.writeText(location.href); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* clipboard blocked: the URL is in the address bar */ } };
  if (p.error) return <Failure what="This bundle's plan" error={p.error} />;
  const steps = p.plan!.steps;
  const grants = steps.flatMap((s) => (s.entry.permissions ?? []).map((g) => ({ ...g, step: s.n })));
  const never = [...new Set(steps.flatMap((s) => s.entry.never_touches ?? []))];

  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs"><Link to="/bundles" aria-label="Back to bundles"><Back /></Link><Link to="/bundles">Bundles</Link><span>/</span><span aria-current="page">{b.name}</span></nav>
      <div className="hero" style={{ alignItems: 'flex-start' }}>
        <div className="hero__text">
          <div className="row" style={{ gap: 14 }}><h1 className="h1 h1--sm">{b.name}</h1><StatusTag status={b.status} /></div>
          <span className="small muted"><span className="mono">{b.workspace}</span> · <span className="mono">{steps.length}</span> templates · built by {own ? 'you' : b.createdBy} · updated {when(b.updatedAt)}{b.reviewedBy ? ` · reviewed by ${b.reviewedBy === me.email ? 'you' : b.reviewedBy}` : ''}</span>
        </div>
        <div className="row" style={{ flexShrink: 0 }}>
          <button className="btn btn--secondary" onClick={copy}>{copied ? 'Link copied' : 'Copy link'}</button>
          <button className="btn btn--secondary" disabled={busy === 'zip'} onClick={download}>{busy === 'zip' ? 'Preparing…' : b.status === 'approved' || b.status === 'deployed' ? 'Download .zip' : 'Download for review'}</button>
          {(b.status === 'draft' || b.status === 'changes_requested') && own && <>
            <button className="btn btn--secondary" onClick={() => nav(`/setup?edit=${b.id}`)}>Edit</button>
            <button className="btn btn--primary" disabled={!!busy} onClick={() => act('submit')}>Send for review</button></>}
          {b.status === 'approved' && <button className="btn btn--primary" disabled={!!busy} onClick={() => act('mark_deployed')}>Mark as deployed</button>}
          {b.status === 'deployed' && <button className="btn btn--primary" onClick={() => nav(`/bundles/${b.id}/verify`)}>Verify</button>}
        </div>
      </div>
      {err && <Failure what="That action" error={new Error(err)} />}
      {stale && <div className="callout callout--warn"><strong>The templates changed after this bundle was saved</strong><span className="small" style={{ color: '#F6E2CC' }}>Saved against <span className="mono">{b.catalogCommit}</span>; the catalog is now <span className="mono">{cat.source.commit}</span>. {b.status === 'draft' || b.status === 'changes_requested' ? 'Edit and save it to pick up the current templates before review.' : b.status === 'review_pending' ? 'It cannot be approved until its author re-saves it.' : 'Its download is blocked. Build it again so the new templates are reviewed.'}</span></div>}

      <ol aria-label="Handoff progress" className="progress">
        {STAGES.map((s) => { const cls = s.done.includes(b.status) ? 'done' : s.now.includes(b.status) ? 'now' : 'todo'; return (
          <li key={s.key} className={cls}><div className="bar" /><b>{s.name}</b><span className="small muted">{{
            built: own ? 'You' : b.createdBy, review: b.reviewedBy ?? (b.status === 'changes_requested' ? 'Changes requested' : 'A security reviewer'),
            deploy: b.status === 'approved' ? 'DevOps runs deploy.sh' : b.status === 'deployed' ? 'Marked deployed' : 'After approval', verify: b.verify ? `${b.verify.results.filter((r) => r.status === 'passed').length} of ${b.verify.results.length} checks passed` : 'Paste verify.sh output',
          }[s.key]}</span></li>); })}
      </ol>

      <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1.15fr) minmax(0, 1fr)', alignItems: 'start' }}>
        <section className="card" aria-labelledby="h-sec" style={{ boxShadow: b.status === 'review_pending' ? 'inset 0 0 0 1px rgba(255,77,135,0.45)' : undefined }}>
          <div className="card__hd">
            <div><h2 id="h-sec" className="card__title">Security review</h2><span className="small muted">{reviewer && b.status === 'review_pending' ? 'Assigned to you · ' : ''}every role this bundle asks for, and where</span></div>
            <span className="mono small muted">{grants.length} grants</span>
          </div>
          {grants.length ? <table className="tbl"><thead><tr><th>Step</th><th>Who</th><th>Role</th><th>Scope</th><th>Why</th></tr></thead>
            <tbody>{grants.map((g, i) => <tr key={i} style={{ cursor: 'default' }}><td className="mono small">{String(g.step).padStart(2, '0')}</td><td className="small">{g.who}</td><td style={{ fontWeight: 600 }}>{g.role}</td><td className="mono small">{g.scope}</td><td className="small muted">{g.why}</td></tr>)}</tbody></table>
            : <div className="empty">The templates in this bundle record no permissions yet. Read each template before approving.</div>}
          {never.length > 0 && <div style={{ padding: '14px 20px', boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.06)' }}>
            <h3 className="section-label" style={{ marginBottom: 10 }}>Never touches</h3>
            <ul className="list" style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 8 }}>{never.map((n) => <li key={n} className="li"><Never />{n}</li>)}</ul>
          </div>}
          {b.status === 'review_pending' && <div style={{ padding: '14px 20px', boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.06)', display: 'flex', flexDirection: 'column', gap: 10 }}>
            {reviewer ? <>
              {asking && <div className="field"><label htmlFor="note">What needs to change</label><textarea id="note" className="textarea" style={{ minHeight: 80, whiteSpace: 'pre-wrap', fontFamily: 'var(--font-primary)', fontSize: 13 }} value={note} onChange={(e) => setNote(e.target.value)} /></div>}
              <div className="row">
                <span className="grow small muted">Approving lets DevOps deploy it. You cannot review a bundle you built.</span>
                {asking ? <><button className="btn btn--tertiary" onClick={() => setAsking(false)}>Cancel</button><button className="btn btn--secondary" disabled={!note.trim() || !!busy} onClick={() => act('request_changes', note)}>Send request</button></>
                  : <><button className="btn btn--secondary" onClick={() => setAsking(true)}>Request changes</button><button className="btn btn--primary" disabled={!!busy} onClick={() => act('approve')}>Approve for deploy</button></>}
              </div></>
              : <span className="small muted">{own ? 'Waiting on a security reviewer. Copy the link and send it to them.' : 'Only someone in the security group can review this bundle.'}</span>}
          </div>}
        </section>

        <section className="card" aria-labelledby="h-dev">
          <div className="card__hd"><div><h2 id="h-dev" className="card__title">Deploy</h2><span className="small muted">deploy.sh previews by default; <span className="mono">./deploy.sh apply</span> deploys, asking before each step</span></div>
            <span className="tag tag--gray">{b.status === 'approved' ? 'Ready to deploy' : b.status === 'deployed' ? 'Deployed' : 'Waiting on review'}</span></div>
          <div style={{ padding: '12px 20px', display: 'flex', flexDirection: 'column', gap: 8 }}>
            {steps.map((s) => <div key={s.n} className="row small" style={{ gap: 8 }}><span className="mono muted">{String(s.n).padStart(2, '0')}</span><Link to={`/templates/${s.entry.id}`} style={{ color: 'var(--fg)', fontWeight: 600 }}>{s.entry.title}</Link><span className="mono muted">{s.format.label}</span>
              {s.missing.length > 0 && <span className="tag tag--yellow" style={{ marginLeft: 'auto' }}>{s.missing.length} still needed</span>}{s.secrets.length > 0 && <span className="tag tag--gray" style={{ marginLeft: s.missing.length ? 0 : 'auto' }}>{s.secrets.length} asked at deploy</span>}</div>)}
          </div>
          <pre className="code" style={{ margin: '0 20px 16px', maxHeight: 360 }}>{deploySh(p.plan!, b)}</pre>
          <div className="small muted" style={{ padding: '0 20px 16px' }}>{p.plan!.files.length} template files at their repo paths, checked against the catalog when downloaded. Runs in a cloud shell or any shell with the {b.cloud === 'azure' ? 'Azure CLI and Bicep' : b.cloud === 'aws' ? 'AWS CLI' : 'Terraform and gcloud'}. Credentials never leave that shell.</div>
        </section>
      </div>

      {b.events && b.events.length > 0 && <section className="card card--pad" aria-labelledby="h-trail">
        <h2 id="h-trail" className="section-label" style={{ marginBottom: 10 }}>Review trail</h2>
        <ol className="list" style={{ gap: 6 }}>{b.events.map((e, i) => <li key={i} className="row small" style={{ gap: 12 }}><span className="mono muted" style={{ width: 190, flexShrink: 0, whiteSpace: 'nowrap' }}>{new Date(e.at).toLocaleString()}</span><b style={{ width: 150 }}>{e.type.replace('_', ' ')}</b><span className="muted">{e.by}</span>{e.note && <span style={{ color: 'var(--fg-3)' }}>— {e.note}</span>}</li>)}</ol>
      </section>}
    </main>
  );
}

export function BundleDetail({ me }: { me: Me }) {
  const { id } = useParams();
  const cat = useAsync(() => api.catalog(), []);
  const b = useAsync(() => api.bundle(id!), [id]);
  if (cat.loading || b.loading) return <main className="page"><Loading what="the bundle" /></main>;
  if (cat.error) return <main className="page"><Failure what="The catalog" error={cat.error} retry={cat.reload} /></main>;
  if (b.error) return <main className="page"><Failure what="The bundle" error={b.error} retry={b.reload} /></main>;
  return <Detail b={b.data!} cat={cat.data!} me={me} onChange={() => b.reload()} />;
}
