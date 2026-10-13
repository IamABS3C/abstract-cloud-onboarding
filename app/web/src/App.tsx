import { useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes, useLocation, useNavigate } from 'react-router';
import { currentUser, handleCallback, initAuth, type Me } from './auth';
import { needsSignIn } from './catalog';
import { loadConfig } from './config';
import { Assurance } from './pages/Assurance';
import { Home } from './pages/Home';
import { Notes } from './pages/Notes';
import { Setup } from './pages/Setup';
import { Steps } from './pages/Steps';
import { SignIn } from './pages/SignIn';
import { TemplateDetail } from './pages/TemplateDetail';
import { Templates } from './pages/Templates';
import { UseCases } from './pages/UseCases';
import { Header, Loading } from './ui';

function Callback({ onDone }: { onDone: () => void }) {
  const nav = useNavigate();
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { handleCallback().then((to) => { onDone(); nav(to, { replace: true }); }, (e: Error) => setErr(e.message)); }, []);
  return err ? <div className="page"><div className="callout callout--error"><strong>Sign-in did not complete.</strong><span className="small">{err}</span><a href="/">Start again</a></div></div> : <Loading what="your session" />;
}

/** Public pages render for everyone; staff pages show the sign-in card until someone signs in. */
function Shell({ me, canSignIn }: { me: Me | null; canSignIn: boolean }) {
  const loc = useLocation();
  if (needsSignIn(loc.pathname) && !me) return canSignIn ? <SignIn /> : <div className="page"><h1 className="h1">Staff pages are not available on this site</h1><a href="/">Go home</a></div>;
  return (
    <div className="shell">
      <Header me={me} canSignIn={canSignIn} />
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/setup/:cloud" element={<Setup />} />
        <Route path="/setup/:cloud/steps" element={<Steps />} />
        <Route path="/templates" element={<Templates />} />
        <Route path="/templates/:id" element={<TemplateDetail me={me} />} />
        <Route path="/use-cases" element={<UseCases />} />
        <Route path="/notes" element={<Notes />} />
        <Route path="/assurance" element={<Assurance />} />
        <Route path="*" element={<div className="page"><h1 className="h1">No such page</h1><a href="/">Go home</a></div>} />
      </Routes>
    </div>
  );
}

export function App() {
  const [boot, setBoot] = useState<{ me: Me | null; canSignIn: boolean } | null>(null);
  const refresh = () => currentUser().then((me) => setBoot({ me, canSignIn: true }));
  useEffect(() => {
    // A site without config.json still serves every public page; only staff sign-in needs it.
    loadConfig().then((c) => { initAuth(c); return location.pathname === '/auth/callback' ? setBoot({ me: null, canSignIn: true }) : refresh(); })
      .catch(() => setBoot({ me: null, canSignIn: false }));
  }, []);
  if (!boot) return <Loading what="Cloud Onboarding" />;
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/auth/callback" element={<Callback onDone={refresh} />} />
        <Route path="*" element={<Shell me={boot.me} canSignIn={boot.canSignIn} />} />
      </Routes>
    </BrowserRouter>
  );
}
