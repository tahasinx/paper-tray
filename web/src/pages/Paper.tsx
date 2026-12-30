import { ArrowLeft, BookCheck, CircleAlert, Download, MousePointerClick, Plus, RefreshCw, RotateCcw, Trash2, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { call, useApi, type Box, type Detail, type Doc, type FieldName, type Fields, type Kind, type Row, type Supplier, type Worry } from '../api';
import type { Key } from '../messages';
import { Loaded, NumberInput, submit, useAction, useClerk, useWords } from '../ui';
import { picked } from '../values';

const SURE = 0.85;
const what = { supplier: 'text', number: 'code', po: 'code', date: 'date', due: 'date', net: 'amount', tax: 'amount', total: 'amount' } as const;
type Spot = FieldName | `row${number}`;

/** The page with a highlighter over everything that was read. With a field open, every word can be clicked into it. */
function Sheets({ d, active, onPick, onSpot }: { d: Detail; active: Spot | null; onPick?: (page: number, word: number) => void; onSpot: (s: Spot) => void }) {
  const w = useWords();
  const lit = useRef<HTMLButtonElement>(null);
  useEffect(() => { lit.current?.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); }, [active]);
  return <div className="sheets">{d.pages.map((p) => {
    const place = ([x, y, a, b]: Box, by = 0.004) => ({ left: `${(x - by) * 100}%`, width: `${(a + 2 * by) * 100}%`, top: `${((y - by) * p.width / p.height) * 100}%`, height: `${((b + 2 * by) * p.width / p.height) * 100}%` });
    const spots: [Spot, Box, number][] = [...(Object.entries(d.said.fields) as [FieldName, { box: Box | null; page: number; sure: number; value: unknown }][]).filter(([, f]) => f.box && f.page === p.number && f.value !== null).map(([n, f]) => [n, f.box!, f.sure] as [Spot, Box, number]), ...d.rows.flatMap((r, i) => (r.box && (r.page ?? 0) === p.number ? [[`row${i}`, r.box, r.sure ?? 1] as [Spot, Box, number]] : []))];
    return <div key={p.number} className="sheet"><img src={`/api/documents/${d.row.id}/pages/${p.number}`} width={p.width} height={p.height} alt={w.t('paper.page', { n: p.number + 1 })} />
      {onPick && p.words.map((word, i) => <button key={i} type="button" tabIndex={-1} className="word" style={place([word[1], word[2], word[3], word[4]], 0.002)} aria-label={word[0]} onMouseDown={(e) => { e.preventDefault(); onPick(p.number, i); }} />)}
      {spots.map(([n, box, sure]) => <button key={n} ref={active === n ? lit : undefined} type="button" className={`mark ${sure < SURE ? 'doubt' : ''} ${active === n ? 'on' : ''} ${n.startsWith('row') ? 'line' : ''}`} style={place(box)} aria-label={w.t('paper.show', { what: n.startsWith('row') ? w.t('paper.row', { n: Number(n.slice(3)) + 1 }) : w.t(`field.${n as FieldName}`) })} onClick={() => onSpot(n)} />)}</div>;
  })}</div>;
}

function Worries({ list }: { list: Worry[] }) {
  const w = useWords();
  return list.length === 0 ? null : <ul className="worries">{list.map((x, i) => <li key={i}><CircleAlert /><span>{w.t(`worry.${x.code}` as Key, Object.fromEntries(x.values.map((v, k) => [k, w.said(v)])))}{x.document && <> <Link to={`/papers/${x.document}`}>{w.t('worry.open')}</Link></>}{x.code === 'order' && <> <Link to="/orders">{w.t('worry.compare')}</Link></>}</span></li>)}</ul>;
}

function Check({ d }: { d: Detail }) {
  const w = useWords();
  const go = useNavigate();
  const suppliers = useApi<Supplier[]>('/suppliers');
  const [kind, setKind] = useState<Kind>(d.row.kind);
  const [f, setF] = useState<Fields>(d.fields);
  const [rows, setRows] = useState<Row[]>(d.rows);
  const [worries, setWorries] = useState(d.worries);
  const [active, setActive] = useState<Spot | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const { busy, run, note } = useAction();
  const said = d.said.fields;
  const set = (name: FieldName, value: string | number | null) => setF((old) => ({ ...old, [name]: value === '' ? null : value }));
  const setRow = (i: number, part: Partial<Row>) => setRows((old) => old.map((r, k) => (k === i ? { ...r, ...part } : r)));
  const save = async () => { const result = await call<Worry[]>('PUT', `/documents/${d.row.id}`, { ...f, kind, rows: rows.map(({ text, quantity, price, amount }) => ({ text, quantity, price: price ?? null, amount: amount ?? null })) }); setWorries(result); return result; };
  const pick = (page: number, i: number) => {
    if (!active || active.startsWith('row') || active === 'currency') return;
    const value = picked(d.pages[page]!.words, i, what[active as keyof typeof what]);
    if (value !== null) set(active as FieldName, value);
  };
  const field = (name: FieldName, input: (common: { id: string; onFocus: () => void; className: string }) => React.ReactNode, needed = true) => {
    const s = said[name];
    const untouched = s && s.value === f[name];
    const doubt = f[name] === null ? needed : !!untouched && s.value !== null && s.sure < SURE;
    return <div className={`field ${active === name ? 'open' : ''}`}><label htmlFor={name}>{w.t(`field.${name}`)}</label>{input({ id: name, onFocus: () => setActive(name), className: doubt ? 'doubt' : '' })}{doubt && <small className="doubt-text">{w.t(f[name] === null ? 'paper.missing' : 'paper.doubt')}</small>}</div>;
  };
  const text = (name: 'supplier' | 'number' | 'po') => (c: object) => <input {...c} list={name === 'supplier' ? 'suppliers' : undefined} maxLength={name === 'supplier' ? 200 : 60} autoComplete="off" value={f[name] ?? ''} onChange={(e) => set(name, e.target.value)} />;
  const day = (name: 'date' | 'due') => (c: object) => <input {...c} type="date" value={f[name] ?? ''} onChange={(e) => set(name, e.target.value)} />;
  const money = (name: 'net' | 'tax' | 'total') => (c: object) => <NumberInput {...c} min={undefined} step={0.01} value={f[name]} onChange={(v) => set(name, v)} />;
  const next = async () => { const open = (await call<Doc[]>('GET', '/documents')).filter((x) => x.state === 'check' && x.id !== d.row.id); void go(open[0] ? `/papers/${open[0].id}` : '/tray'); };
  const invoice = kind === 'invoice';
  return <div className="desk"><Sheets d={d} active={active} onPick={active && !active.startsWith('row') && active !== 'currency' ? pick : undefined} onSpot={(s) => { setActive(s); form.current?.querySelector<HTMLElement>(`#${s}`)?.focus({ preventScroll: true }); }} />
    <form ref={form} className={`answers k-${kind}`} onSubmit={submit(() => run(async () => { await save(); await call('POST', `/documents/${d.row.id}/approve`); await next(); }))}>
      <Worries list={worries} />
      <p className="tip-line"><MousePointerClick />{w.t('paper.pick')}</p>
      <div className="field"><label htmlFor="kind">{w.t('field.kind')}</label><select id="kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>{(['invoice', 'note', 'other'] as const).map((k) => <option key={k} value={k}>{w.t(`kind.${k}`)}</option>)}</select></div>
      {field('supplier', text('supplier'))}<datalist id="suppliers">{suppliers.data?.map((s) => <option key={s.id} value={s.name} />)}</datalist>
      <div className="pair">{field('number', text('number'))}{field('po', text('po'), false)}</div><div className="pair">{field('date', day('date'))}{invoice && field('due', day('due'), false)}</div>
      {invoice && <><div className="pair">{field('net', money('net'), false)}{field('tax', money('tax'), false)}</div><div className="pair">{field('total', money('total'))}{field('currency', (c) => <select {...c} value={f.currency ?? ''} onChange={(e) => set('currency', e.target.value)}><option value="" />{[...new Set([f.currency, 'BDT', 'EUR', 'USD', 'GBP', 'INR', 'CNY', 'SEK'])].filter((x): x is string => !!x).map((x) => <option key={x}>{x}</option>)}</select>)}</div></>}
      <fieldset><legend>{w.t('paper.rows')}</legend><ul className="lines">{rows.map((r, i) => <li key={i} className={`${active === `row${i}` ? 'open' : ''} ${(r.sure ?? 1) < 0.7 ? 'doubt' : ''}`} onFocus={() => setActive(`row${i}`)}><input id={`row${i}`} aria-label={w.t('row.text', { n: i + 1 })} maxLength={300} value={r.text} onChange={(e) => setRow(i, { text: e.target.value })} /><div><label>{w.t('row.quantity')}<NumberInput min={undefined} value={r.quantity} onChange={(quantity) => setRow(i, { quantity })} /></label>{invoice && <><label>{w.t('row.price')}<NumberInput min={undefined} value={r.price ?? null} onChange={(price) => setRow(i, { price })} /></label><label>{w.t('row.amount')}<NumberInput min={undefined} value={r.amount ?? null} onChange={(amount) => setRow(i, { amount })} /></label></>}<button type="button" className="btn quiet square" aria-label={w.t('row.remove', { n: i + 1 })} onClick={() => setRows(rows.filter((_, k) => k !== i))}><X /></button></div></li>)}</ul><button type="button" className="link" onClick={() => setRows([...rows, { text: '', quantity: null }])}><Plus />{w.t('row.add')}</button></fieldset>
      <div className="save-bar"><button className="btn main big" disabled={busy}><BookCheck />{w.t('paper.approve')}</button><button type="button" className="btn" disabled={busy} onClick={() => run(async () => { await save(); return w.t('common.saved'); })}>{w.t('paper.keep')}</button>{note}</div>
      <div className="actions minor"><button type="button" className="link" disabled={busy} onClick={() => run(async () => { await call('POST', `/documents/${d.row.id}/again`); location.reload(); })}><RefreshCw />{w.t('paper.again')}</button><a className="link" href={`/api/documents/${d.row.id}/file`}><Download />{w.t('paper.file')}</a><button type="button" className="link" disabled={busy} onClick={() => run(async () => { await call('DELETE', `/documents/${d.row.id}`); void go('/tray'); })}><Trash2 />{w.t('paper.delete')}</button></div></form></div>;
}

function Done({ d }: { d: Detail }) {
  const w = useWords();
  const clerk = useClerk();
  const [active, setActive] = useState<Spot | null>(null);
  const { busy, run, note } = useAction();
  const names = (['supplier', 'number', 'date', 'due', 'po', 'net', 'tax', 'total'] as const).filter((n) => d.fields[n] !== null);
  const say = (n: (typeof names)[number]) => { const v = d.fields[n]!; return typeof v === 'number' ? w.money(v, d.fields.currency) : n === 'date' || n === 'due' ? w.fullDay(v) : v; };
  return <div className="desk"><Sheets d={d} active={active} onSpot={setActive} /><div className={`answers k-${d.row.kind}`}><dl className="facts">{names.map((n) => <div key={n} className={active === n ? 'open' : ''} onMouseEnter={() => setActive(n)}><dt>{w.t(`field.${n}`)}</dt><dd>{say(n)}{d.changed?.includes(n) && <small>{w.t('paper.corrected')}</small>}</dd></div>)}</dl>
    {d.rows.length > 0 && <div className="scroll"><table><thead><tr><th>{w.t('paper.rows')}</th><th className="num">{w.t('row.quantity')}</th>{d.row.kind === 'invoice' && <><th className="num">{w.t('row.price')}</th><th className="num">{w.t('row.amount')}</th></>}</tr></thead><tbody>{d.rows.map((r, i) => <tr key={i}><td>{r.text}</td><td className="num">{r.quantity !== null && w.exact(r.quantity)}</td>{d.row.kind === 'invoice' && <><td className="num">{r.price != null && w.exact(r.price)}</td><td className="num">{r.amount != null && w.money(r.amount, null)}</td></>}</tr>)}</tbody></table></div>}
    {d.approvedAt && <p className="soft">{w.t('paper.approvedBy', { name: d.row.approvedBy ?? '', time: w.moment(d.approvedAt) })}</p>}<div className="actions minor"><a className="link" href={`/api/documents/${d.row.id}/file`}><Download />{w.t('paper.file')}</a>{clerk && <button className="link" disabled={busy} onClick={() => run(async () => { await call('POST', `/documents/${d.row.id}/reopen`); })}><RotateCcw />{w.t('paper.reopen')}</button>}</div>{note}</div></div>;
}

export function PaperPage() {
  const w = useWords();
  const clerk = useClerk();
  const { id } = useParams();
  // Loaded once: a refresh in the background must not run over what somebody is typing.
  const page = useApi<Detail>(`/documents/${id}`, 3_600_000);
  return <><Link className="back" to="/tray"><ArrowLeft />{w.t('nav.tray')}</Link><Loaded from={page}>{(d) => <><header className="head"><div><h1>{d.row.supplier ?? d.row.name}</h1><p>{w.t(`kind.${d.row.kind}`)}{d.row.number && ` ${d.row.number}`}. {w.t('paper.added', { name: d.row.addedBy, time: w.moment(d.row.addedAt) })}</p></div></header>{d.row.state === 'check' && clerk ? <Check key={d.row.id} d={d} /> : d.row.state === 'waiting' || d.row.state === 'reading' ? <p className="empty">{w.t('tray.reading', { name: d.row.name })}</p> : <Done key={d.row.id} d={d} />}</>}</Loaded></>;
}
