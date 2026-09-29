import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { Link, NavLink } from 'react-router';
import { STATUS, type Status } from './api';
import { signOut, type Me } from './auth';
import { TIER, type Tier } from './catalog';

export function TierChip({ tier }: { tier: Tier }) {
  const t = TIER[tier] ?? TIER['not-graded'];
  return <span className="tier" title={`${t.label}: ${t.means}`}><i style={{ background: t.dot }} />{t.label}</span>;
}
export function StatusTag({ status }: { status: Status }) {
  const s = STATUS[status];
  return <span className={`tag tag--${s.tone}`}>{s.label}</span>;
}
export function CloudBadge({ cloud }: { cloud: string }) {
  return <span className="badge">{cloud === 'gcp' ? 'GCP' : cloud.toUpperCase()}</span>;
}

export const Arrow = () => <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M3 7h8M8 4l3 3-3 3" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /></svg>;
export const Chevron = () => <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M5 3l4 4-4 4" fill="none" stroke="#A09B9E" strokeWidth="1.5" strokeLinecap="round" /></svg>;
export const Back = () => <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3L5 8l5 5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" /></svg>;
export const Never = () => <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="5" fill="none" stroke="#807B7D" strokeWidth="1.3" /><path d="M2.5 9.5l7-7" stroke="#807B7D" strokeWidth="1.3" /></svg>;
export const Tick = ({ color = '#0AB16B' }: { color?: string }) => <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="6" fill="none" stroke={color} strokeWidth="1.4" /><path d="M4.2 7.2l1.9 1.9 3.8-4" fill="none" stroke={color} strokeWidth="1.4" strokeLinecap="round" /></svg>;
export const Square = () => <svg width="6" height="6" viewBox="0 0 6 6" style={{ marginTop: 7 }} aria-hidden="true"><rect width="6" height="6" rx="1" fill="#EAEAEA" /></svg>;

export function Loading({ what }: { what: string }) {
  return <div className="loading" role="status"><span className="spinner" />Loading {what}…</div>;
}

/** A failed read is said out loud, never drawn as empty. */
export function Failure({ what, error, retry }: { what: string; error: unknown; retry?: () => void }) {
  return (
    <div className="callout callout--error" role="alert">
      <strong>{what} could not be read.</strong>
      <span className="small">{(error as Error)?.message ?? String(error)} This is not the same as nothing being there.</span>
      {retry && <div><button className="btn btn--secondary btn--sm" onClick={retry}>Try again</button></div>}
    </div>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [state, set] = useState<{ data?: T; error?: unknown; loading: boolean }>({ loading: true });
  const seq = useRef(0);
  const run = useCallback(() => {
    const n = ++seq.current;
    set((s) => ({ ...s, loading: true, error: undefined }));
    fn().then((data) => n === seq.current && set({ data, loading: false }), (error) => n === seq.current && set({ error, loading: false }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(run, [run]);
  return { ...state, reload: run, set: (data: T) => set({ data, loading: false }) };
}

const initials = (email: string) => email.split('@')[0]!.split(/[.\-_]/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join('') || '?';

export function Header({ me, workspace }: { me: Me; workspace?: string }) {
  const [open, setOpen] = useState(false);
  const nav: [string, string][] = [['/', 'Home'], ['/templates', 'Templates'], ['/setup', 'Guided setup'], ['/bundles', 'Bundles'], ['/assurance', 'Assurance']];
  return (
    <header className="hdr">
      <Link to="/" className="hdr__brand"><img src="/logo-mark.svg" alt="Abstract" />Cloud Onboarding</Link>
      <nav aria-label="Primary" className="hdr__nav">
        {nav.map(([to, label]) => <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => (isActive ? 'active' : '')}>{label}</NavLink>)}
      </nav>
      <div className="hdr__right">
        {workspace && <span className="hdr__tenant">{workspace}</span>}
        <div className="menu">
          <button className="avatar" style={{ all: 'unset', cursor: 'pointer' }} aria-haspopup="menu" aria-expanded={open} aria-label={`Account: ${me.email}`} onClick={() => setOpen(!open)}>
            <span className="avatar">{initials(me.email)}</span>
          </button>
          {open && (
            <div className="menu__pop" role="menu">
              <span className="small muted" style={{ padding: '6px 8px' }}>{me.email}</span>
              <span className="small muted" style={{ padding: '0 8px 6px' }}>{me.groups.length ? me.groups.join(', ') : 'No role yet'}</span>
              <button role="menuitem" className="btn btn--tertiary" style={{ justifyContent: 'flex-start' }} onClick={() => signOut()}>Sign out</button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

export function Hero({ eyebrow, title, lede, actions, small }: { eyebrow?: string; title: ReactNode; lede?: ReactNode; actions?: ReactNode; small?: boolean }) {
  return (
    <div className="hero">
      <div className="hero__text">
        {eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h1 className={small ? 'h1 h1--sm' : 'h1'}>{title}</h1>
        {lede && <p className="lede">{lede}</p>}
      </div>
      {actions && <div className="row" style={{ flexShrink: 0 }}>{actions}</div>}
    </div>
  );
}

export const when = (iso: string) => {
  const d = new Date(iso);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 1) return 'Just now';
  if (mins < 60) return `${mins} min ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)} h ago`;
  if (mins < 60 * 48) return 'Yesterday';
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
};
