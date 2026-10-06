import { signIn } from '../auth';

export function SignIn() {
  return (
    <main className="signin">
      <section className="signin__brand">
        <img src="/logo-white.svg" alt="Abstract Security" style={{ height: 30, alignSelf: 'flex-start' }} />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div style={{ width: 56, height: 3, background: 'var(--pink)' }} />
          <h1 style={{ fontSize: 40, lineHeight: '48px', fontWeight: 800, letterSpacing: -0.8 }}>Connect AWS, Azure and Google Cloud to Abstract, one reviewed template at a time.</h1>
          <p style={{ fontSize: 16, lineHeight: '24px', color: 'var(--fg-2)' }}>Every template shows what it creates, what it never touches and how well it is proven — before anyone on your team deploys it.</p>
        </div>
        <span className="small muted">Nothing deploys from this site. Secrets never pass through it.</span>
      </section>
      <section className="signin__form">
        <div className="card" style={{ width: 400, padding: 32, display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <h2 style={{ fontSize: 22, lineHeight: '28px', fontWeight: 800 }}>Staff sign-in</h2>
            <span className="small muted">For Abstract staff. Customers do not need an account: every template is public.</span>
          </div>
          <button className="btn btn--primary btn--lg" onClick={() => signIn()}>Continue to sign in</button>
          <div className="row" style={{ alignItems: 'flex-start', padding: '12px 14px', borderRadius: 6, background: 'var(--chip)' }}>
            <svg style={{ flexShrink: 0, marginTop: 1 }} width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="7" width="10" height="7" rx="1.5" fill="none" stroke="#A09B9E" strokeWidth="1.3" /><path d="M5.5 7V5a2.5 2.5 0 015 0v2" fill="none" stroke="#A09B9E" strokeWidth="1.3" /></svg>
            <span className="small" style={{ color: 'var(--fg-3)' }}>You enter your password and a code from your authenticator app on the secure sign-in page. Every account uses multi-factor sign-in.</span>
          </div>
          <span className="small muted">No account? Access is by invitation only. Ask your Abstract team.</span>
        </div>
      </section>
    </main>
  );
}
