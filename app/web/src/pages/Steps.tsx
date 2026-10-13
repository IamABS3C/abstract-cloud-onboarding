import { type ReactNode, useEffect, useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';
import { CLOUDS, type Cloud } from '../catalog';
import { setupLink } from '../guides';
import {
  type Answers, type Item, type PathId, type Role, type StepGuide, type WalkStep, answersFrom, fill, grantCommand,
  loadSteps, matches, parts, roleWhere, templateFor, usable, valid, visibleRoles, visibleSteps,
} from '../steps';
import { Back, Failure, Loading, useAsync } from '../ui';

const STORE = (cloud: string) => `abstract-steps-values-${cloud}`;
// The values stay in this browser only: an organization ID or an email never goes into a link someone forwards.
function loadValues(cloud: string): Record<string, string> {
  try { return JSON.parse(localStorage.getItem(STORE(cloud)) ?? '{}') ?? {}; } catch { return {}; }
}
function saveValues(cloud: string, v: Record<string, string>) {
  try { localStorage.setItem(STORE(cloud), JSON.stringify(v)); } catch { /* private window: the page still works */ }
}

function Copy({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return <button type="button" className="btn btn--tertiary btn--sm" onClick={() => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); })}>{done ? 'Copied' : label}</button>;
}

/** Text with placeholders filled; what is still to be typed is marked. [[Label]] is a console label. */
export function Rich({ text, values }: { text: string; values: Record<string, string> }) {
  const out: ReactNode[] = [];
  text.split(/(\[\[.+?\]\])/).forEach((chunk, i) => {
    const ui = /^\[\[(.+)\]\]$/.exec(chunk);
    const body = parts(ui?.[1] ?? chunk, values).map((p, j) => p.open
      ? <mark key={j} className="ph" title="Fill this in under Your values">{p.text}</mark> : <span key={j}>{p.text}</span>);
    out.push(ui ? <b key={i} className="ui-label">{body}</b> : <span key={i}>{body}</span>);
  });
  return <>{out}</>;
}

function Command({ cmd, values, label = 'Command' }: { cmd: string; values: Record<string, string>; label?: string }) {
  const open = parts(cmd, values).some((p) => p.open);
  return (
    <div className="wk-cmd">
      <pre className="code" aria-label={label}><Rich text={cmd} values={values} /></pre>
      <div className="wk-cmd__copy"><Copy text={fill(cmd, values)} /></div>
      {open && <span className="small wk-cmd__hint">Fill in the marked values under Your values first.</span>}
    </div>
  );
}

function ItemView({ it, values, cloud }: { it: Item; values: Record<string, string>; cloud: string }) {
  if (it.run) return <Command cmd={it.run} values={values} />;
  if (it.paste) return <Command cmd={it.paste} values={values} label="Text to paste" />;
  if (it.note) return <div className="callout callout--info" role="note"><span className="small"><Rich text={it.note} values={values} /></span></div>;
  if (it.warn) return <div className="callout callout--warn" role="note"><strong className="small">Careful</strong><span className="small"><Rich text={it.warn} values={values} /></span></div>;
  if (it.shot) return <figure className="wk-shot"><img src={`/guide/${cloud}/${it.shot}`} alt={it.alt} loading="lazy" /><figcaption className="small muted">{it.alt}</figcaption></figure>;
  if (it.open) return <a className="btn btn--secondary btn--sm" href={fill(it.open, values)} target="_blank" rel="noopener noreferrer" style={{ alignSelf: 'flex-start' }}>Open {it.label}</a>;
  return <p style={{ margin: 0 }}><Rich text={it.say ?? ''} values={values} /></p>;
}

/** How to grant a role in the console, as the live console labels it (read 2026-10-13). A grant on a billing account or on
 *  one service account has no click path here, so those show the command instead. */
function consoleGrant(r: Role, a: Answers): string | null {
  if (r.kind === 'billing' || r.kind === 'service_account') return null;
  return `On the [[IAM]] page, select ${roleWhere(r, a)} and click [[Grant access]]. In [[New principals]] enter the principal, in [[Role]] search for ${r.title} and pick it, and click [[Save]].`;
}

function Roles({ g, s, a, values }: { g: StepGuide; s: WalkStep; a: Answers; values: Record<string, string> }) {
  const roles = visibleRoles(s, a);
  if (!roles.length) return null;
  const sets = [...new Set(roles.map((r) => r.set))];
  return (
    <section className="card card--well card--pad wk-roles" aria-label="Who needs which role">
      <h4 className="section-label" style={{ margin: 0 }}>Who needs which role</h4>
      {sets.map((set) => (
        <div key={set} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <p className="small" style={{ margin: 0 }}><b>{g.role_sets[set]?.title}.</b> <span className="muted">{g.role_sets[set]?.for}</span></p>
          <ul className="wk-role-list">{roles.filter((r) => r.set === set).map((r) => (
            <li key={`${r.set}-${r.role}-${r.kind}`}>
              <details>
                <summary>
                  <span className={`chip ${r.need === 'required' ? 'chip--req' : ''}`}>{r.need}</span>
                  <b>{r.title}</b> <code className="small">{r.role}</code> <span className="small muted">on {roleWhere(r, a)}: {r.why.replace('{scope_name}', a.scope).replace(/\((steps?) /, '(guided script $1 ')}</span>
                </summary>
                <div className="wk-role-grant">
                  <p className="small muted" style={{ margin: 0 }}>Permissions it is needed for: {r.permissions.map((p) => p.replace('{scope}', `resourcemanager.${a.scope}s`)).join(', ')}</p>
                  {a.path === 'console' && consoleGrant(r, a)
                    ? <p className="small" style={{ margin: 0 }}><Rich text={consoleGrant(r, a)!} values={values} /> The principal is <Rich text={(g.members[r.set] ?? '').replace(/^(user|serviceAccount):/, '')} values={values} />.</p>
                    : <><span className="small">Grant it, one binding, nothing else in the policy changes:</span><Command cmd={grantCommand(g, r, a)} values={values} /></>}
                </div>
              </details>
            </li>))}</ul>
        </div>
      ))}
      <p className="small muted" style={{ margin: 0 }}>
        {a.path === 'console'
          ? <>Check what you hold, groups and inherited roles included, with <b className="ui-label">Policy Troubleshooter</b> (IAM &amp; Admin): enter your email, the resource and one permission above, then <b className="ui-label">Check access</b>.</>
          : <>Check them all at once, changing nothing, with the guided script: <code><Rich text="./tools/gcp-guided-setup/abstract-gcp-setup.sh --grant YOUR_EMAIL --check" values={values} /></code>{a.path === 'infra' ? ' (add --for infra-manager for the deployment roles)' : ''}.</>}
      </p>
    </section>
  );
}

const PATH_LABEL: Record<PathId, string> = { console: 'Google Cloud console', cli: 'Command line', infra: 'Infrastructure Manager' };

export function StepView({ g, n, s, items, a, values }: { g: StepGuide; n: number; s: WalkStep; items: Item[]; a: Answers; values: Record<string, string> }) {
  return (
    <li id={`s-${s.id}`} className="card card--pad wk-step" style={{ listStyle: 'none' }}>
      <div className="row row--wrap" style={{ gap: 8 }}>
        <span className="mono wk-step__n">{n}</span>
        <h3 className="card__title" style={{ margin: 0, fontSize: 18 }}>{s.title}</h3>
        {s.optional && <span className="chip">Optional</span>}
        {s.script_step && <span className="chip" title="The guided script does this step too">Script step {s.script_step}</span>}
      </div>
      <p style={{ margin: 0 }}>{s.lede}</p>
      <Roles g={g} s={s} a={a} values={values} />
      <div className="wk-path-body" aria-label={PATH_LABEL[a.path as PathId]}>
        <span className="section-label">{PATH_LABEL[a.path as PathId]}</span>
        {items.map((it, i) => <ItemView key={i} it={it} values={values} cloud={g.cloud} />)}
      </div>
      {templateFor(s, a) && <p className="small" style={{ margin: 0 }}>Terraform template that does the same: <Link to={`/templates/${templateFor(s, a)}`}>{templateFor(s, a)}</Link></p>}
      {s.check && <div className="callout callout--ok"><strong className="small">How you know it worked</strong><span className="small"><Rich text={s.check} values={values} /></span></div>}
      {s.trouble?.length ? <details className="small"><summary style={{ cursor: 'pointer', fontWeight: 600 }}>If it does not work</summary>
        <table className="tbl small" style={{ marginTop: 8 }}><tbody>{s.trouble.map((t) => <tr key={t.if}><td style={{ fontWeight: 600, verticalAlign: 'top' }}>{t.if}</td><td><Rich text={t.then} values={values} /></td></tr>)}</tbody></table>
      </details> : null}
      {s.docs.length ? <p className="small" style={{ margin: 0 }}><span className="muted">Google documentation: </span>
        {s.docs.map((d, i) => <span key={d.url}>{i ? ' · ' : ''}<a href={d.url} target="_blank" rel="noopener noreferrer">{d.title}</a></span>)}</p> : null}
    </li>
  );
}

function Sidebar({ g, a, setA, values, setValue }: { g: StepGuide; a: Answers; setA: (k: string, v: string) => void; values: Record<string, string>; setValue: (k: string, v: string) => void }) {
  return (
    <aside className="wk-steps-side" aria-label="Your choices and values">
      {g.choices.map((c) => (
        <fieldset key={c.id} className="wk-seg">
          <legend className="section-label">{c.ask}</legend>
          <div className="wk-seg__opts" role="radiogroup" aria-label={c.ask}>{c.options.map((o) => (
            <button key={o.id} type="button" role="radio" aria-checked={a[c.id] === o.id} className="wk-seg__btn" onClick={() => setA(c.id, o.id)}>{o.label}</button>))}</div>
          <p className="small muted" style={{ margin: 0 }}>{c.options.find((o) => o.id === a[c.id])?.help}</p>
        </fieldset>
      ))}
      <fieldset className="wk-seg">
        <legend className="section-label">Your values</legend>
        <p className="small muted" style={{ margin: 0 }}>Typed once, filled into every command and click path. They stay in this browser.</p>
        {g.values.filter((v) => matches(v.when, a)).map((v) => {
          const ok = valid(v, values[v.key] ?? '');
          return (
            <label key={v.key} className="wk-field">
              <span className="small">{v.label}</span>
              <input className="mono small" value={values[v.key] ?? ''} placeholder={v.example} spellCheck={false} autoComplete="off"
                aria-invalid={!ok} onChange={(e) => setValue(v.key, e.target.value)} />
              {!ok ? <span className="small wk-field__err">Does not look like {v.label.toLowerCase()}, for example {v.example}</span>
                : v.help ? <span className="small muted">{v.help}</span> : null}
            </label>
          );
        })}
      </fieldset>
    </aside>
  );
}

function Walk({ g }: { g: StepGuide }) {
  const [sp, setSp] = useSearchParams();
  const a = answersFrom(g, sp);
  const [values, setValues] = useState(() => loadValues(g.cloud));
  useEffect(() => saveValues(g.cloud, values), [g.cloud, values]);
  const shown = useMemo(() => visibleSteps(g, a), [g, JSON.stringify(a)]);
  const safe = useMemo(() => usable(g.values, values), [g, values]);
  const setA = (k: string, v: string) => setSp({ ...a, [k]: v } as Record<string, string>, { replace: true });
  const setValue = (k: string, v: string) => setValues((x) => ({ ...x, [k]: v }));
  return (
    <main className="page" style={{ gap: 18 }}>
      <nav aria-label="Breadcrumb" className="crumbs"><Link to={setupLink(g.cloud, [])} aria-label="Back"><Back /></Link><Link to="/">Home</Link><span>/</span><Link to={setupLink(g.cloud, [])}>Set up Google Cloud</Link><span>/</span><span aria-current="page">Step by step</span></nav>
      <div className="hero__text"><span className="eyebrow">Step by step</span><h1 className="h1 h1--sm">{g.title}</h1><p className="lede">{g.intro}</p></div>
      <div className="wk-steps-layout">
        <Sidebar g={g} a={a} setA={setA} values={values} setValue={setValue} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0 }}>
          <nav aria-label="Steps" className="card card--pad wk-steps-toc">
            <ol>{shown.map(({ step }, i) => <li key={step.id}><a href={`#s-${step.id}`}>{i + 1}. {step.title}</a></li>)}</ol>
          </nav>
          <ol style={{ display: 'flex', flexDirection: 'column', gap: 12, margin: 0, padding: 0 }}>
            {shown.map(({ step, items }, i) => <StepView key={step.id} g={g} n={i + 1} s={step} items={items} a={a} values={safe} />)}
          </ol>
        </div>
      </div>
    </main>
  );
}

export function Steps() {
  const { cloud } = useParams();
  const data = useAsync(() => loadSteps(), []);
  if (data.loading) return <main className="page"><Loading what="the step-by-step guide" /></main>;
  if (data.error) return <main className="page"><Failure what="The step-by-step guide" error={data.error} retry={data.reload} /></main>;
  const g = CLOUDS.some((c) => c.id === cloud) ? data.data!.guides[cloud as Cloud] : undefined;
  if (!g) return <main className="page"><h1 className="h1">No step-by-step guide for {cloud}</h1><Link to="/">Go home</Link></main>;
  return <Walk g={g} />;
}
