import { useSearchParams } from 'react-router';
import { api } from '../api';
import { Failure, Hero, Loading, useAsync } from '../ui';

export function Notes() {
  const [sp, setSp] = useSearchParams();
  const s = useAsync(() => api.staff(), []);
  const open = sp.get('path');
  const note = s.data?.notes.find((x) => x.path === open);
  return (
    <main className="page">
      <Hero eyebrow="Staff" title="Internal notes" lede="Never published. Engagement notes, reviews and migration records from internal/." />
      {s.loading ? <Loading what="notes" /> : s.error ? <Failure what="Notes" error={s.error} retry={s.reload} /> : (
        <div className="grid" style={{ gridTemplateColumns: '320px minmax(0, 1fr)', alignItems: 'start' }}>
          <ul className="list card card--pad">{s.data!.notes.map((n) => (
            <li key={n.path}><button className="btn btn--tertiary btn--sm" style={{ justifyContent: 'flex-start', textAlign: 'left' }} aria-current={open === n.path} onClick={() => setSp({ path: n.path })}>{n.title}</button></li>))}</ul>
          {note
            ? <section className="card card--pad"><p className="mono small muted">{note.path}</p><pre className="code" style={{ whiteSpace: 'pre-wrap' }}>{note.text}</pre></section>
            : <p className="muted">Pick a note.</p>}
        </div>
      )}
    </main>
  );
}
