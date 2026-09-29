import { useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes, useNavigate } from 'react-router';
import { currentUser, handleCallback, initAuth, type Me } from './auth';
import { loadConfig } from './config';
import { Assurance } from './pages/Assurance';
import { Guide } from './pages/Guide';
import { Home } from './pages/Home';
import { SignIn } from './pages/SignIn';
import { TemplateDetail } from './pages/TemplateDetail';
import { Templates } from './pages/Templates';
import { Header, Loading } from './ui';

function Callback({ onDone }: { onDone: () => void }) {
  const nav = useNavigate();
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { handleCallback().then((to) => { onDone(); nav(to, { replace: true }); }, (e: Error) => setErr(e.message)); }, []);
  return err ? <div className="page"><div className="callout callout--error"><strong>Sign-in did not complete.</strong><span className="small">{err}</span><a href="/">Start again</a></div></div> : <Loading what="your session" />;
}

export function App() {
  const [boot, setBoot] = useState<{ me: Me | null; error?: string } | null>(null);
  const refresh = () => currentUser().then((me) => setBoot({ me }));
  useEffect(() => {
    loadConfig().then((c) => { initAuth(c); return location.pathname === '/auth/callback' ? setBoot({ me: null }) : refresh(); })
      .catch((e: Error) => setBoot({ me: null, error: e.message }));
  }, []);
  if (!boot) return <Loading what="Cloud Onboarding" />;
  if (boot.error) return <div className="page"><div className="callout callout--error"><strong>This site is not configured.</strong><span className="small">{boot.error}</span></div></div>;
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/auth/callback" element={<Callback onDone={refresh} />} />
        <Route path="*" element={boot.me ? (
          <div className="shell">
            <Header me={boot.me} />
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/templates" element={<Templates />} />
              <Route path="/templates/:id" element={<TemplateDetail />} />
              <Route path="/guides/:cloud" element={<Guide />} />
              <Route path="/assurance" element={<Assurance />} />
              <Route path="*" element={<div className="page"><h1 className="h1">No such page</h1><a href="/">Go home</a></div>} />
            </Routes>
          </div>
        ) : <SignIn />} />
      </Routes>
    </BrowserRouter>
  );
}
