import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import { api, type Bundle, type Target } from '../api';
import type { Me } from '../auth';
import { deployFormat } from '../bundle';
import { CLOUDS, type Catalog, type Cloud, type Entry, type Param, TIER, defaultText } from '../catalog';
import { FLOWS } from '../flows';
import { Failure, Loading, useAsync } from '../ui';
import { lastWorkspace, rememberWorkspace } from '../workspace';

const STEPS = ['Cloud', 'Scope', 'Add-ons', 'Parameters', 'Name and save'];
type Values = Record<string, Record<string, string>>;

function ParamInput({ p, value, onChange }: { p: Param; value: string; onChange: (v: string) => void }) {
  const id = `p-${p.name}`;
  const opts = p.allowed?.length ? p.allowed.map(String) : p.type.toLowerCase() === 'bool' ? ['true', 'false'] : null;
  const invalid = p.required && !value;
  return (
    <div className="field">
      <label htmlFor={id} className="mono" style={{ fontSize: 13 }}>{p.name}{p.required && <span style={{ color: 'var(--amber-text)', fontFamily: 'var(--font-primary)', fontWeight: 400 }}> required</span>}</label>
      {opts ? (
        <select id={id} className="select" value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">{p.default !== null && p.default !== undefined && !p.default_is_expression ? `Default (${defaultText(p)})` : 'Select'}</option>
          {opts.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input id={id} className="input input--mono" value={value} aria-invalid={invalid} placeholder={p.default_is_expression ? 'Computed by the template' : defaultText(p) || 'Type here'} onChange={(e) => onChange(e.target.value)} />
      )}
      {p.description && <span className="help">{p.description}</span>}
    </div>
  );
}

function Builder({ cat, me, editing }: { cat: Catalog; me: Me; editing?: Bundle }) {
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const byId = useMemo(() => new Map(cat.entries.map((e) => [e.id, e])), [cat]);
  const has = (id: string) => byId.has(id);
  const initialCloud = (editing?.cloud ?? sp.get('cloud')) as Cloud | null;
  const [step, setStep] = useState(editing ? 3 : initialCloud ? 1 : 0);
  const [cloud, setCloud] = useState<Cloud | null>(initialCloud && FLOWS[initialCloud] ? initialCloud : null);
  const flow = cloud ? FLOWS[cloud] : null;
  // Editing: the scope is the option whose templates the bundle holds; the rest are add-ons.
  const editIds = new Set(editing?.items.map((i) => i.entryId) ?? []);
  const editScope = editing && flow ? flow.options.find((o) => o.entries.filter(has).length > 0 && o.entries.filter(has).every((id) => editIds.has(id))) : undefined;
  const [scope, setScopeRaw] = useState<string | null>(() => {
    if (!flow) return null;
    if (editing) return editScope?.id ?? null;
    const add = sp.get('add');
    const hit = flow.options.find((o) => add && o.entries.includes(add));
    return hit?.id ?? flow.options[0]!.id;
  });
  const [addons, setAddons] = useState<Set<string>>(() => {
    const s = new Set<string>([...editIds].filter((id) => !editScope?.entries.includes(id)));
    const add = sp.get('add');
    if (add && has(add)) s.add(add);
    return s;
  });
  // A new scope replaces the old one's templates; only real add-ons carry over.
  const setScope = (id: string) => {
    setScopeRaw(id);
    if (flow) setAddons((prev) => new Set([...prev].filter((x) => flow.addons.includes(x) || !flow.options.some((o) => o.entries.includes(x)))));
  };
  const [values, setValues] = useState<Values>(() => Object.fromEntries((editing?.items ?? []).map((i) => [i.entryId, Object.fromEntries(Object.entries(i.params).map(([k, v]) => [k, String(v)]))])));
  const [target, setTarget] = useState<Target>(editing?.target ?? {});
  const [name, setName] = useState(editing?.name ?? '');
  const [workspace, setWorkspace] = useState(editing?.workspace ?? lastWorkspace());
  const [saving, setSaving] = useState(false);
  const [showOpt, setShowOpt] = useState<Set<string>>(new Set());
  const [err, setErr] = useState<string | null>(null);

  const scopeOpt = flow?.options.find((o) => o.id === scope);
  const chosen: Entry[] = [...new Set([...(scopeOpt?.entries ?? []), ...addons])].filter(has).map((id) => byId.get(id)!);
  const fmtOf = (e: Entry) => deployFormat(e, editing?.items.find((i) => i.entryId === e.id)?.formatKind);
  const paramsOf = (e: Entry) => fmtOf(e).parameters.filter((p) => !p.secret);
  const missing = chosen.flatMap((e) => paramsOf(e).filter((p) => p.required && !values[e.id]?.[p.name]).map((p) => `${e.title}: ${p.name}`));
  const needsMg = chosen.some((e) => fmtOf(e).target_scope === 'managementGroup');
  const needsRg = chosen.some((e) => ['bicep', 'arm-json'].includes(fmtOf(e).kind) && (fmtOf(e).target_scope ?? 'resourceGroup') === 'resourceGroup');
  const needsLoc = chosen.some((e) => ['bicep', 'arm-json'].includes(fmtOf(e).kind) && fmtOf(e).target_scope && fmtOf(e).target_scope !== 'resourceGroup');
  const setVal = (eid: string, k: string, v: string) => setValues((s) => ({ ...s, [eid]: { ...(s[eid] ?? {}), [k]: v } }));
  const toggle = (id: string) => setAddons((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  useEffect(() => { if (!name && scopeOpt && cloud) setName(`${CLOUDS.find((c) => c.id === cloud)!.label} — ${scopeOpt.title.toLowerCase()}`); }, [scopeOpt?.id]);

  async function save() {
    setSaving(true); setErr(null);
    const body = {
      name: name.trim(), workspace: workspace.trim(), cloud: cloud!, target,
      items: chosen.map((e) => {
        const declared = new Set(paramsOf(e).map((p) => p.name));
        return { entryId: e.id, formatKind: fmtOf(e).kind, params: Object.fromEntries(Object.entries(values[e.id] ?? {}).filter(([k, v]) => v !== '' && declared.has(k))) };
      }),
    };
    try {
      const b = editing ? await api.update(editing.id, body) : await api.create(body);
      rememberWorkspace(body.workspace);
      nav(`/bundles/${b.id}`);
    } catch (e) { setErr((e as Error).message); setSaving(false); }
  }

  const canNext = step === 0 ? !!cloud : step === 1 ? !!scopeOpt || chosen.length > 0 : true;
  const done = (i: number) => i < step;
  return (
    <main className="page" style={{ display: 'grid', gridTemplateColumns: '220px minmax(0, 1fr) 440px', gap: 32, alignItems: 'start' }}>
      <nav aria-label="Setup steps">
        <ol className="steps">{STEPS.map((s, i) => (
          <li key={s} className={`step${done(i) ? ' step--done' : ''}`} aria-current={i === step ? 'step' : undefined}>
            <span className="step__n">{i + 1}</span>
            <button className="step__label" style={{ all: 'unset', cursor: i <= step || (cloud && i < 4) ? 'pointer' : 'default', fontWeight: i === step ? 700 : 400, color: i <= step ? '#fff' : 'var(--fg-2)' }} disabled={!cloud && i > 0} onClick={() => setStep(i)}>{s}</button>
          </li>))}</ol>
        <p className="small muted" style={{ margin: '16px 12px 0', color: 'var(--muted)' }}>Answers become template parameters. Nothing is deployed from here.</p>
      </nav>

      <section style={{ display: 'flex', flexDirection: 'column', gap: 20, minWidth: 0 }}>
        <div className="hero__text">
          <span className="eyebrow">Step {step + 1} of {STEPS.length}{cloud ? ` · ${CLOUDS.find((c) => c.id === cloud)!.label}` : ''}</span>
          <h1 className="h1">{[ 'Which cloud are you connecting?', flow?.question ?? '', 'Anything else in the same bundle?', 'Fill in what the templates need', 'Name the bundle' ][step]}</h1>
          <p className="lede">{['One bundle is for one cloud. Build another for the next one.', flow?.lede ?? '', 'Each add-on is its own template, deployed in the order shown on the right.', 'Defaults are shown in grey. Secrets are not asked for here: the bundle asks for them when it runs.', 'Security reviews it next. Then DevOps downloads it and runs deploy.sh, which previews before it deploys.'][step]}</p>
        </div>

        {step === 0 && <div className="list" role="radiogroup" aria-label="Cloud">
          {CLOUDS.map((c) => (
            <button key={c.id} role="radio" aria-checked={cloud === c.id} className="choice" onClick={() => { setCloud(c.id); setScopeRaw(FLOWS[c.id].options[0]!.id); setAddons(new Set()); setName(''); }}>
              <span className="choice__dot" /><span style={{ display: 'flex', flexDirection: 'column', gap: 4 }}><span className="choice__title">{c.name}</span><span className="choice__sub">{cat.entries.filter((e) => e.cloud === c.id).length} templates</span></span>
            </button>))}
        </div>}

        {step === 1 && flow && <div className="list" role="radiogroup" aria-label="Scope">
          {flow.options.filter((o) => o.entries.some(has)).map((o) => (
            <button key={o.id} role="radio" aria-checked={scope === o.id} className="choice" onClick={() => setScope(o.id)}>
              <span className="choice__dot" />
              <span className="grow" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <span className="choice__title">{o.title}{o.rec && <span className="chip" style={{ fontSize: 11, fontWeight: 700, whiteSpace: 'nowrap' }}>{o.rec}</span>}</span>
                <span className="choice__sub">{o.sub}</span>
                <span className="small muted">Templates: {o.entries.filter(has).map((id) => byId.get(id)!.title).join(' · ')}</span>
              </span>
            </button>))}
        </div>}

        {step === 2 && flow && <div className="list" role="group" aria-label="Add-ons">
          {flow.addons.filter((id) => has(id) && !scopeOpt?.entries.includes(id)).map((id) => { const e = byId.get(id)!; return (
            <button key={id} role="checkbox" aria-checked={addons.has(id)} className="choice" onClick={() => toggle(id)}>
              <span className="choice__box">{addons.has(id) && <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 6.2l2.3 2.3 4.7-5" fill="none" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" /></svg>}</span>
              <span className="grow" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}><span className="choice__title" style={{ fontSize: 15 }}>{e.title}</span><span className="choice__sub">{e.summary}</span></span>
              <span className="tier"><i style={{ background: TIER[e.tier].dot }} />{TIER[e.tier].label}</span>
            </button>); })}
        </div>}

        {step === 3 && <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {(needsRg || needsMg || needsLoc || cloud === 'aws') && <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <h2 className="card__title" style={{ fontSize: 15 }}>Where it deploys</h2>
            <div className="grid g2">
              {cloud === 'azure' && needsRg && <div className="field"><label htmlFor="t-rg">Resource group</label><input id="t-rg" className="input input--mono" placeholder="rg-abstract-onboarding" value={target.resourceGroup ?? ''} onChange={(e) => setTarget({ ...target, resourceGroup: e.target.value })} /></div>}
              {cloud === 'azure' && (needsLoc || needsMg) && <div className="field"><label htmlFor="t-loc">Deployment location</label><input id="t-loc" className="input input--mono" placeholder="eastus2" value={target.location ?? ''} onChange={(e) => setTarget({ ...target, location: e.target.value })} /></div>}
              {cloud === 'azure' && needsMg && <div className="field"><label htmlFor="t-mg">Management group ID</label><input id="t-mg" className="input input--mono" placeholder="mg-example" value={target.managementGroupId ?? ''} onChange={(e) => setTarget({ ...target, managementGroupId: e.target.value })} /></div>}
              {cloud === 'aws' && <><div className="field"><label htmlFor="t-reg">AWS region</label><input id="t-reg" className="input input--mono" placeholder="us-east-1" value={target.awsRegion ?? ''} onChange={(e) => setTarget({ ...target, awsRegion: e.target.value })} /></div>
                <div className="field"><label htmlFor="t-sp">Stack name prefix</label><input id="t-sp" className="input input--mono" placeholder="abstract" value={target.stackPrefix ?? ''} onChange={(e) => setTarget({ ...target, stackPrefix: e.target.value })} /></div></>}
            </div>
            <span className="help">Leave any of these empty and deploy.sh asks for it before it runs.</span>
          </section>}
          {chosen.map((e) => { const ps = paramsOf(e); const req = ps.filter((p) => p.required); const opt = ps.filter((p) => !p.required); const secrets = fmtOf(e).parameters.filter((p) => p.secret); return (
            <details key={e.id} className="card card--pad" open={req.length > 0} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <summary style={{ cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 10 }}><b style={{ fontSize: 15 }}>{e.title}</b><span className="mono small muted">{fmtOf(e).label}</span><span className="small muted" style={{ marginLeft: 'auto' }}>{req.length} required · {opt.length} optional{secrets.length ? ` · ${secrets.length} asked at deploy` : ''}</span></summary>
              {req.length > 0 && <div className="grid g2" style={{ marginTop: 12 }}>{req.map((p) => <ParamInput key={p.name} p={p} value={values[e.id]?.[p.name] ?? ''} onChange={(v) => setVal(e.id, p.name, v)} />)}</div>}
              {opt.length > 0 && (showOpt.has(e.id)
                ? <div className="grid g2" style={{ marginTop: 12 }}>{opt.map((p) => <ParamInput key={p.name} p={p} value={values[e.id]?.[p.name] ?? ''} onChange={(v) => setVal(e.id, p.name, v)} />)}</div>
                : <button className="btn btn--tertiary btn--sm" style={{ marginTop: 10 }} onClick={() => setShowOpt((s) => new Set(s).add(e.id))}>Show {opt.length} optional parameters{Object.keys(values[e.id] ?? {}).some((k) => opt.some((p) => p.name === k && values[e.id]![k])) ? ' (some changed)' : ''}</button>)}
              {!ps.length && <p className="small muted" style={{ marginTop: 8 }}>No parameters to fill in.</p>}
            </details>); })}
        </div>}

        {step === 4 && <section className="card card--pad" style={{ display: 'flex', flexDirection: 'column', gap: 14, maxWidth: 640 }}>
          <div className="field"><label htmlFor="b-name">Bundle name</label><input id="b-name" className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} /></div>
          <div className="field"><label htmlFor="b-ws">Workspace</label><input id="b-ws" className="input input--mono" placeholder="example-customer" value={workspace} onChange={(e) => setWorkspace(e.target.value.toLowerCase())} /><span className="help">Lower case letters, numbers and hyphens. It names the download and groups bundles.</span></div>
          {missing.length > 0 && <div className="callout callout--warn"><strong>{missing.length} required {missing.length === 1 ? 'value is' : 'values are'} still empty</strong><span className="small" style={{ color: '#F6E2CC' }}>You can save now; the CLI asks for them at deploy time. {missing.slice(0, 4).join(' · ')}{missing.length > 4 ? ' …' : ''}</span></div>}
          <span className="small muted">Saved as {me.email}. A security reviewer who did not build it approves it.</span>
          {err && <Failure what="The bundle" error={new Error(err)} />}
        </section>}

        <div className="row">
          {step > 0 && <button className="btn btn--secondary" onClick={() => setStep(step - 1)}>Back</button>}
          {step < 4 ? <button className="btn btn--primary" disabled={!canNext} onClick={() => setStep(step + 1)}>Continue to {STEPS[step + 1]!.toLowerCase()}</button>
            : <button className="btn btn--primary" disabled={saving || !chosen.length || !name.trim() || !workspace.trim()} onClick={save}>{saving ? 'Saving…' : editing ? 'Save changes' : 'Save bundle'}</button>}
        </div>
      </section>

      <aside className="card" aria-labelledby="h-bundle" style={{ position: 'sticky', top: 80 }}>
        <div className="card__hd"><h2 id="h-bundle" className="card__title">Your bundle</h2><span className="small muted"><span className="mono">{chosen.length}</span> templates</span></div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: '14px 18px' }}>
          {!chosen.length && <p className="small muted">Pick a cloud and a scope to start.</p>}
          {chosen.map((e, i) => { const ps = paramsOf(e); return (
            <div key={e.id} style={{ display: 'flex', flexDirection: 'column', gap: 8, padding: '12px 14px', borderRadius: 6, background: 'var(--chip)' }}>
              <div className="row" style={{ gap: 8 }}><span className="mono small muted">{String(i + 1).padStart(2, '0')}</span><span style={{ width: 6, height: 6, borderRadius: '50%', background: TIER[e.tier].dot }} /><b className="grow" style={{ fontSize: 14 }}>{e.title}</b>{addons.has(e.id) && !scopeOpt?.entries.includes(e.id) && <span className="small muted">add-on</span>}</div>
              <dl className="kv">{ps.filter((p) => p.required || values[e.id]?.[p.name]).slice(0, 5).map((p) => { const v = values[e.id]?.[p.name]; return [
                <dt key={`${p.name}k`}>{p.name}</dt>, <dd key={`${p.name}v`} style={{ color: v ? 'var(--fg)' : 'var(--amber-text)' }}>{v || (p.required ? 'still needed' : '')}</dd>]; })}</dl>
            </div>); })}
        </div>
        <div className="small muted" style={{ padding: '12px 18px', boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.06)' }}>Values in <span style={{ color: 'var(--amber-text)' }}>amber</span> are still needed. The bundle can be saved and handed off before they are filled.</div>
      </aside>
    </main>
  );
}

export function Setup({ me }: { me: Me }) {
  const [sp] = useSearchParams();
  const editId = sp.get('edit');
  const cat = useAsync(() => api.catalog(), []);
  const edit = useAsync(() => (editId ? api.bundle(editId) : Promise.resolve(undefined)), [editId]);
  if (cat.loading || edit.loading) return <main className="page"><Loading what="guided setup" /></main>;
  if (cat.error) return <main className="page"><Failure what="The catalog" error={cat.error} retry={cat.reload} /></main>;
  if (edit.error) return <main className="page"><Failure what="The bundle" error={edit.error} retry={edit.reload} /></main>;
  return <Builder cat={cat.data!} me={me} editing={edit.data} />;
}
