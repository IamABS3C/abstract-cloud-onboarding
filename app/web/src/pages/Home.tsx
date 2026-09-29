import { Link, useNavigate } from 'react-router';
import { api } from '../api';
import { CLOUDS, bestTier, byCloud, kindLabel, type Cloud } from '../catalog';
import { Arrow, Failure, Hero, Loading, StatusTag, TierChip, useAsync, when } from '../ui';

const BLURB: Record<Cloud, string> = {
  aws: 'Any S3-delivered log through SQS — CloudTrail, VPC Flow Logs, load balancers, CloudFront, WAF — plus CloudWatch Logs, Kinesis and Security Lake.',
  azure: 'Every subscription by Azure Policy, Entra ID identity logs, pipeline health alerts, and the Sentinel destination with or without an app registration.',
  gcp: 'All of GCP through the Log Router, org-wide and future projects included, plus GCS notifications, Security Command Center and asset inventory.',
};

export function Home() {
  const nav = useNavigate();
  const cat = useAsync(() => api.catalog(), []);
  const bundles = useAsync(() => api.bundles(), []);
  return (
    <main className="page">
      <Hero eyebrow="Cloud onboarding" title="What do you want to send to Abstract?"
        lede="Pick a cloud to see every template for it, or answer a few questions and get a bundle with the parameters already filled in. You deploy it in your own cloud, with your own credentials."
        actions={<button className="btn btn--primary btn--lg" onClick={() => nav('/setup')}>Start guided setup</button>} />
      {cat.loading ? <Loading what="the catalog" /> : cat.error ? <Failure what="The catalog" error={cat.error} retry={cat.reload} /> : (
        <div className="grid g4">
          {CLOUDS.map((c) => {
            const es = byCloud(cat.data!, c.id);
            const scopes = [...new Set(es.map((e) => e.scope))].slice(0, 4);
            const kinds = [...new Set(es.flatMap((e) => e.formats.map((f) => kindLabel(f.kind))))].filter((k) => k !== 'Parameter file').slice(0, 5);
            return (
              <Link key={c.id} to={`/templates?cloud=${c.id}`} className="card cloud">
                <div className="row" style={{ justifyContent: 'space-between' }}><span className="badge">{c.badge}</span><TierChip tier={bestTier(es)} /></div>
                <div className="cloud__count"><span className="mono">{es.length}</span><span className="muted">templates</span></div>
                <span className="cloud__name">{c.name}</span>
                <p className="small muted" style={{ fontSize: 13, lineHeight: '19px' }}>{BLURB[c.id]}</p>
                <div className="row row--wrap" style={{ gap: 6, marginTop: 'auto' }}>{scopes.map((s) => <span key={s} className="chip">{s}</span>)}</div>
                <span className="mono small muted">{kinds.join(' · ')}</span>
              </Link>
            );
          })}
          <div className="card cloud cloud--gap">
            <div className="row" style={{ justifyContent: 'space-between' }}><span className="badge badge--ghost">OCI</span><span className="tier muted">No native path</span></div>
            <div className="cloud__count"><span style={{ fontSize: 22, fontWeight: 700, color: 'var(--fg-2)' }}>None yet</span></div>
            <span className="cloud__name">Oracle Cloud</span>
            <p className="small muted" style={{ fontSize: 13, lineHeight: '19px' }}>There is no OCI template yet. Until one ships, OCI logs reach Abstract through a syslog or HTTP collector — ask your Abstract team for the collector setup.</p>
          </div>
        </div>
      )}
      <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 420px' }}>
        <section className="card" aria-labelledby="h-b">
          <div className="card__hd"><h2 id="h-b" className="card__title">Pick up where you left off</h2><Link to="/bundles" className="small" style={{ fontWeight: 600 }}>All bundles</Link></div>
          {bundles.loading ? <Loading what="bundles" /> : bundles.error ? <div style={{ padding: 16 }}><Failure what="Bundles" error={bundles.error} retry={bundles.reload} /></div>
            : !bundles.data!.bundles.length ? <div className="empty">No bundles yet. Guided setup builds the first one.</div> : (
            <table className="tbl"><thead><tr><th>Bundle</th><th>Status</th><th>Built by</th><th>Updated</th></tr></thead>
              <tbody>{bundles.data!.bundles.slice(0, 5).map((b) => (
                <tr key={b.id} onClick={() => nav(`/bundles/${b.id}`)}>
                  <td><Link to={`/bundles/${b.id}`} className="name">{b.name}</Link><div className="sub mono">{b.workspace} · {b.itemCount} templates</div></td>
                  <td><StatusTag status={b.status} /></td><td>{b.createdBy}</td><td className="mono small muted">{when(b.updatedAt)}</td>
                </tr>))}</tbody></table>
          )}
        </section>
        <section className="card card--well card--pad" aria-labelledby="h-p" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <h2 id="h-p" className="card__title">Before anything deploys</h2>
          {['Every template lists what it creates and what it will never touch, before you download it.',
            'Nothing runs from this site. It builds the bundle; your team deploys it with your own credentials, and deploy.sh previews first.',
            'Secrets never pass through here. The bundle asks for them when it runs and does not store them.',
            'A bundle is reviewed by someone other than the person who built it.'].map((t, i) => (
            <div key={i} className="row" style={{ alignItems: 'flex-start', gap: 12 }}><span className="mono" style={{ flexShrink: 0, width: 22, height: 22, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, fontWeight: 700, background: 'var(--chip)' }}>{i + 1}</span><p className="small" style={{ fontSize: 13, lineHeight: '19px', color: 'var(--fg-3)' }}>{t}</p></div>
          ))}
          <Link to="/assurance" className="row small" style={{ marginTop: 'auto', fontWeight: 600, gap: 6 }}>Read the assurance pages <Arrow /></Link>
        </section>
      </div>
      {cat.data && <div className="foot"><span>Templates from <span className="mono">{cat.data.source.repo} @ {cat.data.source.commit}</span></span><span>Evidence tier shown on every template</span><span style={{ marginLeft: 'auto' }}>A source that cannot be read is named, never shown as <span className="mono">0</span>.</span></div>}
    </main>
  );
}
