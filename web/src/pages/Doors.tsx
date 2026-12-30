import { ArrowRight } from 'lucide-react';
import { useContext, useState } from 'react';
import { Link } from 'react-router';
import { call, type Me } from '../api';
import { Preferences } from '../Preferences';
import { AppContext, Field, submit, useAction, useWords } from '../ui';

const SOURCE = 'https://github.com/tahasinx/paper-tray';
export function Brand({ to = '/' }: { to?: string }) {
  const w = useWords();
  return <Link className="brand" to={to}><img src="/icon.svg" alt="" width={32} height={32} /><span>{w.t('app.name')}</span></Link>;
}

/** The three copies of a delivery note, torn off a printer, with the highlighter already over them. */
function Copies() {
  const w = useWords();
  return <div className="stack" role="img" aria-label={w.t('land.picture')}><div className="form pink" /><div className="form canary" /><div className="form white"><b><mark>Padma Packaging Ltd.</mark></b><p>{w.t('kind.invoice')} <mark>BL-7731</mark></p><p>20 Dec 2026 <mark>PO-1042</mark></p><hr /><p><span>Corrugated box</span><span>500</span><span>21,000.00</span></p><p><span>Adhesive tape</span><span className="wrong">48</span><span>2,976.00</span></p><p><span>Stretch film</span><span>12</span><span>4,980.00</span></p><hr /><p><span /><span>{w.t('field.total')}</span><mark>33,299.40</mark></p></div></div>;
}

export function Login({ onDone, demo }: { onDone: (me: Me) => void; demo: boolean }) {
  const w = useWords();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const { busy, run, note } = useAction();
  const enter = (mail: string, word: string) => run(async () => onDone(await call<Me>('POST', '/auth/login', { email: mail, password: word })));
  return <div className="door"><header className="bar"><div className="wrap top"><Brand /><span className="gap" /><Preferences /></div></header><main className="wrap login"><div className="entry"><h1>{w.t('login.title')}</h1><form onSubmit={submit(() => enter(email, password))}><Field label={w.t('user.email')}><input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field><Field label={w.t('user.password')}><input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field><button className="btn main" disabled={busy}>{w.t('login.submit')}</button>{note}</form>
    {demo && <div className="demo"><p className="soft">{w.t('login.demo')}</p><div className="actions"><button className="btn" disabled={busy} onClick={() => enter('clerk@demo.test', 'paper-demo')}>{w.t('role.clerk')}</button><button className="btn" disabled={busy} onClick={() => enter('viewer@demo.test', 'paper-demo')}>{w.t('role.viewer')}</button></div></div>}</div><Copies /></main></div>;
}

function Shot({ name, alt }: { name: string; alt: string }) {
  const { lang } = useWords();
  return <>{(['light', 'dark'] as const).map((mode) => <img key={mode} className={`shot in-${mode}`} src={`/shots/${name}-${lang}-${mode}.webp`} alt={alt} width={1360} height={850} />)}</>;
}

export function Landing() {
  const { w, me } = useContext(AppContext);
  const enter = me ? '/tray' : '/login';
  return <div className="door land"><header className="bar"><div className="wrap top"><Brand /><span className="gap" /><Preferences /><Link className="btn main" to={enter}>{w.t(me ? 'land.app' : 'login.submit')}</Link></div></header>
    <main><div className="wrap hero"><div><h1>{w.t('land.title')}</h1><p>{w.t('land.lead')}</p><div className="actions"><Link className="btn main big" to={enter}>{w.t(me ? 'land.app' : 'land.demo')}<ArrowRight /></Link><a className="btn big" href={SOURCE}>{w.t('land.source')}</a></div></div><Copies /></div>
      <div className="wrap"><Shot name="paper" alt={w.t('land.shot')} /></div>
      <section className="wrap part"><h2>{w.t('land.how')}</h2><ol className="steps">{(['land.s1', 'land.s2', 'land.s3', 'land.s4'] as const).map((k) => <li key={k}><h3>{w.t(k)}</h3><p>{w.t(`${k}Text`)}</p></li>)}</ol></section>
      <section className="wrap part duo"><div><h2>{w.t('land.order')}</h2><p>{w.t('land.orderText')}</p></div><Shot name="orders" alt={w.t('land.shot2')} /></section>
      <section className="wrap part duo flip"><div><h2>{w.t('land.honest')}</h2><p>{w.t('land.honestText')}</p></div><Shot name="score" alt={w.t('land.shot3')} /></section>
    </main><footer className="wrap soft">{w.t('land.invented')} <a href={SOURCE}>{w.t('land.source')}</a></footer></div>;
}
