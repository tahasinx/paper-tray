import '@fontsource-variable/schibsted-grotesk';
import '@fontsource-variable/anek-bangla';
import './app.css';
import { ChartNoAxesColumn, Inbox, LogOut, Scale, Settings2 } from 'lucide-react';
import { StrictMode, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes, useLocation } from 'react-router';
import { call, useApi, type Doc, type Me } from './api';
import type { Lang } from './messages';
import { Brand, Landing, Login } from './pages/Doors';
import { ModelPage } from './pages/Model';
import { Orders } from './pages/Orders';
import { PaperPage } from './pages/Paper';
import { Settings } from './pages/Settings';
import { Tray } from './pages/Tray';
import { Preferences, recall, remember } from './Preferences';
import { AppContext, useMe, useWords, words } from './ui';

function Shell({ signOut }: { signOut: () => void }) {
  const w = useWords();
  const me = useMe();
  const { pathname } = useLocation();
  const list = useApi<Doc[]>('/documents', 20_000);
  const open = list.data?.filter((d) => d.state === 'check').length ?? 0;
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return <><a className="skip" href="#main">{w.t('nav.skip')}</a>
    <header className="bar"><div className="wrap top"><Brand to="/tray" /><nav aria-label={w.t('nav.menu')}><NavLink to="/tray"><Inbox /><span>{w.t('nav.tray')}</span>{open > 0 && <b className="n">{w.n(open)}</b>}</NavLink><NavLink to="/orders"><Scale /><span>{w.t('nav.orders')}</span></NavLink><NavLink to="/score"><ChartNoAxesColumn /><span>{w.t('nav.score')}</span></NavLink><NavLink to="/settings"><Settings2 /><span>{w.t('nav.settings')}</span></NavLink></nav><span className="gap" /><Preferences /><button className="btn quiet" onClick={signOut} title={me.name} aria-label={w.t('nav.signOut')}><LogOut /><span className="wide-only">{w.t('nav.signOut')}</span></button></div></header>
    <main id="main" className="wrap page"><Outlet /></main></>;
}

function App() {
  const [lang, change] = useState<Lang>(() => (recall('lang') ?? (navigator.language.startsWith('bn') ? 'bn' : 'en')) === 'bn' ? 'bn' : 'en');
  const [me, setMe] = useState<Me | null>();
  const [demo, setDemo] = useState(false);
  const w = useMemo(() => words(lang), [lang]);
  const setLang = (l: Lang) => { remember('lang', l); change(l); };
  useEffect(() => { document.documentElement.lang = lang; document.title = w.t('app.name'); }, [lang, w]);
  useEffect(() => {
    call<Me | null>('GET', '/auth/me').then(setMe, () => setMe(null));
    call<{ demo: boolean }>('GET', '/status').then((s) => setDemo(s.demo), () => undefined);
    const out = () => setMe(null);
    window.addEventListener('signed-out', out);
    return () => window.removeEventListener('signed-out', out);
  }, []);
  if (me === undefined) return null;
  const signOut = () => { void call('POST', '/auth/logout').catch(() => undefined).finally(() => setMe(null)); };
  return <AppContext value={{ w, me, setLang }}><Routes>
    <Route index element={<Landing />} />
    <Route path="login" element={me ? <Navigate to="/tray" replace /> : <Login onDone={setMe} demo={demo} />} />
    <Route element={me ? <Shell signOut={signOut} /> : <Navigate to="/login" replace />}>
      <Route path="tray" element={<Tray />} /><Route path="papers/:id" element={<PaperPage />} /><Route path="orders" element={<Orders />} /><Route path="score" element={<ModelPage />} /><Route path="settings" element={<Settings />} />
    </Route>
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes></AppContext>;
}

const theme = recall('theme');
if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
createRoot(document.getElementById('root')!).render(<StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>);
