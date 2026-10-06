import { Link, useNavigate } from 'react-router';
import { CLOUDS, type Cloud, type Template, loadPublic, roleName } from '../catalog';
import { CloudBadge, Failure, Hero, Loading, useAsync } from '../ui';

const BLURB: Record<Cloud, string> = {
  aws: 'Any S3-delivered log through SQS — CloudTrail, VPC Flow Logs, load balancers, CloudFront, WAF — plus CloudWatch Logs, Kinesis and Security Lake.',
  azure: 'Event Hubs for every Azure log, every subscription by Azure Policy, Entra ID identity logs, health alerts, and the Sentinel destination.',
  gcp: 'All of Google Cloud through the Log Router, org-wide and future projects included, plus Workspace, Security Command Center and asset changes.',
};
// Where most onboardings begin, in the order they are deployed. Ids are template.yml ids.
const START: { id: string; why: string }[] = [
  { id: 'azure-foundation-event-hub', why: 'Every Azure path sends into this. Deploy it first.' },
  { id: 'azure-source-all-logs-management-group-policy', why: 'Then every subscription, including future ones, streams to it.' },
  { id: 'azure-source-entra-id-logs-tenant', why: 'Identity logs are tenant-wide and no policy covers them. Set once.' },
  { id: 'aws-source-cloudtrail-s3-sqs', why: 'Every AWS API call, through S3 and SQS.' },
  { id: 'gcp-source-audit-logs-organization', why: 'One organization sink sends all of Google Cloud.' },
];

function StartRow({ t, why }: { t: Template; why: string }) {
  const nav = useNavigate();
  return (
    <tr onClick={() => nav(`/templates/${t.id}`)}>
      <td><CloudBadge cloud={t.cloud} /></td>
      <td><Link to={`/templates/${t.id}`} className="name">{t.title}</Link><div className="sub">{why}</div></td>
      <td><span className="chip">{roleName(t.role)}</span></td>
      <td style={{ textAlign: 'right' }}><Link to={`/templates/${t.id}`} className="btn btn--secondary btn--sm">{t.links.deploy_to_azure ? 'Deploy to Azure' : t.launch_stack_key ? 'Launch Stack' : t.links.cloud_shell ? 'Open in Cloud Shell' : 'Deploy'}</Link></td>
    </tr>
  );
}

export function Home() {
  const cat = useAsync(() => loadPublic(), []);
  return (
    <main className="page">
      <Hero eyebrow="Cloud onboarding" title="Deploy Abstract into your cloud"
        lede="Pick a template, see what it builds and what it never touches, and deploy it in your own cloud with your own credentials." />
      {cat.loading ? <Loading what="the templates" /> : cat.error ? <Failure what="The templates" error={cat.error} retry={cat.reload} /> : <>
        <div className="grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
          {CLOUDS.map((c) => {
            const ts = cat.data!.templates.filter((t) => t.cloud === c.id);
            return (
              <Link key={c.id} to={`/templates?cloud=${c.id}`} className="card cloud">
                <span className="badge">{c.badge}</span>
                <div className="cloud__count"><span className="mono">{ts.length}</span><span className="muted">templates</span></div>
                <span className="cloud__name">{c.name}</span>
                <p className="small muted" style={{ fontSize: 13, lineHeight: '19px' }}>{BLURB[c.id]}</p>
              </Link>
            );
          })}
        </div>
        <section className="card" aria-labelledby="h-start">
          <div className="card__hd"><h2 id="h-start" className="card__title">Start here</h2><Link to="/templates" className="small" style={{ fontWeight: 600 }}>All {cat.data!.templates.length} templates</Link></div>
          <table className="tbl"><thead><tr><th>Cloud</th><th>Template</th><th>Kind</th><th aria-label="Deploy" /></tr></thead>
            <tbody>{START.map((s) => { const t = cat.data!.templates.find((x) => x.id === s.id); return t ? <StartRow key={s.id} t={t} why={s.why} /> : null; })}</tbody></table>
        </section>
        <div className="foot"><span>Every template is public in <a className="mono" href={`https://github.com/${cat.data!.source.repo}`}>{cat.data!.source.repo}</a> @ <span className="mono">{cat.data!.source.commit}</span></span><span>Nothing deploys from this site. Secrets never pass through it.</span></div>
      </>}
    </main>
  );
}
