import { api } from '../api';
import { Failure, Hero, Loading, useAsync } from '../ui';

export function UseCases() {
  const s = useAsync(() => api.staff(), []);
  return (
    <main className="page">
      <Hero eyebrow="Staff" title="AWS use cases from the Launchpad" lede="Read-only. Each scenario says when to use it and what it needs." />
      {s.loading ? <Loading what="use cases" /> : s.error ? <Failure what="Use cases" error={s.error} retry={s.reload} /> : (
        <div className="list">{s.data!.scenarios.map(({ id, title, category, difficulty, whenToUse, ...rest }) => (
          <details key={id} className="card card--pad">
            <summary style={{ cursor: 'pointer' }}><b>{title}</b> <span className="chip">{category}</span> <span className="chip">{difficulty}</span></summary>
            <p className="small" style={{ marginTop: 8 }}>{whenToUse}</p>
            <pre className="code" style={{ marginTop: 8 }}>{JSON.stringify(rest, null, 2)}</pre>
          </details>))}</div>
      )}
    </main>
  );
}
