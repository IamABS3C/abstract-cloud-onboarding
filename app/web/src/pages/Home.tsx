import { useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api';
import { CLOUDS, bestTier, byCloud, kindLabel, recommended, type Catalog, type Cloud, type Entry } from '../catalog';
import { downloadTemplate } from '../download';
import { Arrow, CloudBadge, Failure, Hero, Loading, TierChip, useAsync } from '../ui';

const BLURB: Record<Cloud, string> = {
  aws: 'Any S3-delivered log through SQS — CloudTrail, VPC Flow Logs, load balancers, CloudFront, WAF — plus CloudWatch Logs, Kinesis and Security Lake.',
  azure: 'Event Hubs for every Azure log, every subscription by Azure Policy, Entra ID identity logs, health alerts, and the Sentinel destination.',
  gcp: 'All of GCP through the Log Router, org-wide and future projects included, plus GCS notifications, Security Command Center and asset inventory.',
};

// Where most onboardings begin, in the order they are deployed. Ids are app/catalog/entries.yml ids.
const START: { id: string; why: string }[] = [
  { id: 'aws.s3-sqs.cloudformation', why: 'Most AWS logs already land in S3. One stack per source.' },
  { id: 'azure.event-hub.source', why: 'Every Azure path sends into this. Deploy it first.' },
  { id: 'azure.policy.log-streams', why: 'Then every subscription, including future ones, streams to it.' },
  { id: 'azure.entra.diagnostics', why: 'Identity logs are tenant-wide and no policy covers them. Set once.' },
  { id: 'gcp.pubsub.audit-logs', why: 'One organization sink sends all of Google Cloud.' },
  { id: 'azure.sentinel.destination', why: 'Send Abstract data on to Microsoft Sentinel.' },
];

function StartRow({ e, why, cat }: { e: Entry; why: string; cat: Catalog }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const f = recommended(e);
  const get = async () => { setBusy(true); setErr(null); try { await downloadTemplate(e, f, cat); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); } };
  return (
    <tr style={{ cursor: 'default' }}>
      <td><CloudBadge cloud={e.cloud} /></td>
      <td><Link to={`/templates/${e.id}`} className="name">{e.title}</Link><div className="sub">{err ?? why}</div></td>
      <td className="mono small" style={{ color: 'var(--fg-3)' }}>{kindLabel(f.kind)}</td>
      <td><TierChip tier={f.tier} /></td>
      <td style={{ textAlign: 'right' }}><button className="btn btn--secondary btn--sm" disabled={busy} onClick={get}>{busy ? 'Preparing…' : 'Download'}</button></td>
    </tr>
  );
}

export function Home() {
  const cat = useAsync(() => api.catalog(), []);
  return (
    <main className="page">
      <Hero eyebrow="Cloud onboarding" title="Deploy Abstract into your cloud"
        lede="Every AWS, Azure and Google Cloud template, with what it creates, what it never touches and the permissions it needs. Download a template and deploy it in your own cloud, with your own credentials." />
      {cat.loading ? <Loading what="the templates" /> : cat.error ? <Failure what="The templates" error={cat.error} retry={cat.reload} /> : <>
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
        <div className="grid" style={{ gridTemplateColumns: 'minmax(0, 1fr) 400px', alignItems: 'start' }}>
          <section className="card" aria-labelledby="h-start">
            <div className="card__hd"><h2 id="h-start" className="card__title">Start here</h2><Link to="/templates" className="small" style={{ fontWeight: 600 }}>All {cat.data!.entries.length} templates</Link></div>
            <table className="tbl"><thead><tr><th>Cloud</th><th>Template</th><th>Format</th><th>Evidence</th><th aria-label="Download" /></tr></thead>
              <tbody>{START.map((s) => { const e = cat.data!.entries.find((x) => x.id === s.id); return e ? <StartRow key={s.id} e={e} why={s.why} cat={cat.data!} /> : null; })}</tbody></table>
          </section>
          <section className="card card--well card--pad" aria-labelledby="h-p" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <h2 id="h-p" className="card__title">Before anything deploys</h2>
            {['Every template lists what it creates and what it will never touch, before you download it.',
              'Nothing runs from this site. You deploy the template in your own cloud, with your own credentials.',
              'Secrets never pass through here. Templates ask for them at deploy time.',
              'Each download is checked against the catalog, file by file, before it is saved.'].map((t, i) => (
              <div key={i} className="row" style={{ alignItems: 'flex-start', gap: 12 }}><span className="mono" style={{ flexShrink: 0, width: 22, height: 22, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, fontWeight: 700, background: 'var(--chip)' }}>{i + 1}</span><p className="small" style={{ fontSize: 13, lineHeight: '19px', color: 'var(--fg-3)' }}>{t}</p></div>
            ))}
            <Link to="/assurance" className="row small" style={{ marginTop: 'auto', fontWeight: 600, gap: 6 }}>Read the assurance pages <Arrow /></Link>
          </section>
        </div>
        <div className="foot"><span>Templates from <span className="mono">{cat.data!.source.repo} @ {cat.data!.source.commit}</span></span><span>Evidence tier shown on every template</span></div>
      </>}
    </main>
  );
}
