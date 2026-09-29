import { Link, useNavigate } from 'react-router';
import { api } from '../api';
import { Failure, Hero, Loading, StatusTag, useAsync, when } from '../ui';

export function Bundles() {
  const nav = useNavigate();
  const b = useAsync(() => api.bundles(), []);
  return (
    <main className="page">
      <Hero eyebrow="Bundles" title="Every bundle, and who it is waiting on" actions={<button className="btn btn--primary" onClick={() => nav('/setup')}>Build a bundle</button>} />
      <section className="card" style={{ overflow: 'hidden' }}>
        {b.loading ? <Loading what="bundles" /> : b.error ? <div style={{ padding: 16 }}><Failure what="Bundles" error={b.error} retry={b.reload} /></div>
          : !b.data!.bundles.length ? <div className="empty">No bundles yet. <Link to="/setup">Guided setup</Link> builds the first one.</div> : (
          <table className="tbl">
            <thead><tr><th>Bundle</th><th>Cloud</th><th>Status</th><th>Waiting on</th><th>Built by</th><th>Updated</th></tr></thead>
            <tbody>{b.data!.bundles.map((x) => (
              <tr key={x.id} onClick={() => nav(`/bundles/${x.id}`)}>
                <td><Link to={`/bundles/${x.id}`} className="name">{x.name}</Link><div className="sub mono">{x.workspace} · {x.itemCount} templates</div></td>
                <td className="mono small" style={{ fontWeight: 700 }}>{x.cloud === 'gcp' ? 'GCP' : x.cloud.toUpperCase()}</td>
                <td><StatusTag status={x.status} /></td>
                <td className="small">{{ draft: 'Its author, to send for review', review_pending: 'A security reviewer', changes_requested: 'Its author, to make changes', approved: 'DevOps, to deploy', deployed: 'Verify' }[x.status]}</td>
                <td className="small">{x.createdBy}</td>
                <td className="mono small muted">{when(x.updatedAt)}</td>
              </tr>))}</tbody>
          </table>)}
      </section>
    </main>
  );
}
