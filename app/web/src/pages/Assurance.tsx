import { Link } from 'react-router';
import { api } from '../api';
import { cloudName, loadPublic } from '../catalog';
import { Failure, Hero, Loading, useAsync } from '../ui';

export function Assurance() {
  const d = useAsync(async () => ({ pub: await loadPublic(), staff: await api.staff() }), []);
  return (
    <main className="page">
      <Hero eyebrow="Staff" title="How each template is proven" lede="Every template passes validate, generate --check, lint and the publish gates in CI. Canary templates are also deployed and torn down in a test account." />
      {d.loading ? <Loading what="assurance" /> : d.error ? <Failure what="Assurance" error={d.error} retry={d.reload} /> : (
        <section className="card"><table className="tbl">
          <thead><tr><th>Template</th><th>Cloud</th><th>Live test</th><th>Lint waivers</th></tr></thead>
          <tbody>{d.data!.pub.templates.map((t) => { const s = d.data!.staff.templates[t.id]; return (
            <tr key={t.id} style={{ cursor: 'default' }}>
              <td><Link to={`/templates/${t.id}`} className="name">{t.title}</Link></td>
              <td>{cloudName(t.cloud)}</td>
              <td>{s?.live_test === 'canary' ? 'Canary' : 'Static'}</td>
              <td className="mono small">{s?.lint_skip.length ?? 0}</td>
            </tr>); })}</tbody>
        </table></section>
      )}
    </main>
  );
}
