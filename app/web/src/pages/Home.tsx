import { Link } from 'react-router';
import { CLOUDS, type Cloud, loadPublic } from '../catalog';
import { Failure, Hero, Loading, useAsync } from '../ui';

const BLURB: Record<Cloud, string> = {
  aws: 'Any S3-delivered log through SQS — CloudTrail, VPC Flow Logs, load balancers, CloudFront, WAF — plus CloudWatch Logs, Kinesis and Security Lake.',
  azure: 'Event Hubs for every Azure log, every subscription by Azure Policy, Entra ID identity logs, health alerts, and the Sentinel destination.',
  gcp: 'All of Google Cloud through the Log Router, org-wide and future projects included, plus Workspace, Security Command Center and asset changes.',
};
export function Home() {
  const cat = useAsync(() => loadPublic(), []);
  return (
    <main className="page">
      <Hero eyebrow="Cloud onboarding" title="Send your cloud logs to Abstract"
        lede="Pick your cloud and answer a few questions. You get one plan: every step in order, who does it and where, from checking what you already have to cleaning it all up. Everything deploys in your own cloud, with your own credentials." />
      {cat.loading ? <Loading what="the templates" /> : cat.error ? <Failure what="The templates" error={cat.error} retry={cat.reload} /> : <>
        <div className="grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
          {CLOUDS.map((c) => {
            const ts = cat.data!.templates.filter((t) => t.cloud === c.id);
            return (
              <Link key={c.id} to={`/setup/${c.id}`} className="card cloud">
                <span className="badge">{c.badge}</span>
                <span className="cloud__name">Set up {c.label}</span>
                <p className="small muted" style={{ fontSize: 13, lineHeight: '19px' }}>{BLURB[c.id]}</p>
                <span className="small muted"><span className="mono">{ts.length}</span> templates · Start →</span>
              </Link>
            );
          })}
        </div>
        <Link to="/templates" className="small" style={{ fontWeight: 600 }}>Browse all {cat.data!.templates.length} templates</Link>
        <div className="foot"><span>Every template is public in <a className="mono" href={`https://github.com/${cat.data!.source.repo}`}>{cat.data!.source.repo}</a> @ <span className="mono">{cat.data!.source.commit}</span></span><span>Nothing deploys from this site. Secrets never pass through it.</span></div>
      </>}
    </main>
  );
}
