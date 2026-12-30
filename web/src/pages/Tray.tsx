import { Camera, CircleAlert, Download, Eye, FileUp, LoaderCircle, Search, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { ApiError, asBase64, call, useApi, type Doc } from '../api';
import { Head, Loaded, useAction, useClerk, useWords } from '../ui';

function Letterbox() {
  const w = useWords();
  const samples = useApi<string[]>('/samples', 600_000);
  const [over, setOver] = useState(false);
  const [refused, setRefused] = useState<{ name: string; why: string }[]>([]);
  const { busy, run } = useAction();
  const send = (files: { name: string; content: () => Promise<Blob> }[]) => run(async () => {
    const no: { name: string; why: string }[] = [];
    for (const f of files) try { await call('POST', '/documents', { name: f.name, data: await asBase64(await f.content()) }); } catch (e) { no.push({ name: f.name, why: w.error(e instanceof ApiError ? e : new ApiError('unknown')) }); }
    setRefused(no);
  });
  const drop = (list: FileList | null) => { if (list?.length) void send([...list].map((f) => ({ name: f.name, content: () => Promise.resolve(f) }))); };
  return <section className={`letterbox ${over ? 'over' : ''}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); drop(e.dataTransfer.files); }}>
    <div><h2>{w.t('box.title')}</h2><p>{w.t('box.text')}</p></div>
    <div className="actions"><label className="btn main"><FileUp />{w.t(busy ? 'box.busy' : 'box.choose')}<input type="file" multiple accept="image/jpeg,image/png,image/webp,image/tiff,application/pdf" disabled={busy} onChange={(e) => { drop(e.target.files); e.target.value = ''; }} /></label><label className="btn only-phone"><Camera />{w.t('box.camera')}<input type="file" accept="image/*" capture="environment" disabled={busy} onChange={(e) => { drop(e.target.files); e.target.value = ''; }} /></label></div>
    {samples.data && samples.data.length > 0 && <p className="try">{w.t('box.try')} {samples.data.map((name) => <button key={name} className="link" disabled={busy} onClick={() => send([{ name, content: async () => (await fetch(`/api/samples/${name}`)).blob() }])}>{name.replace(/^try-|\.\w+$/g, '').replaceAll('-', ' ')}</button>)}</p>}
    <div role="status">{refused.map((r) => <p key={r.name} className="note bad"><CircleAlert />{r.name}: {r.why}</p>)}</div></section>;
}

function Sheet({ d }: { d: Doc }) {
  const w = useWords();
  return <Link to={`/papers/${d.id}`} className={`copy k-${d.kind}`}><div className="peek"><img src={`/api/documents/${d.id}/pages/0`} alt="" loading="lazy" /></div><div className="copy-text"><small>{w.t(`kind.${d.kind}`)}{d.number && ` ${d.number}`}</small><h3>{d.supplier ?? d.name}</h3><p>{d.total !== null ? <b>{w.money(d.total, d.currency)}</b> : d.day && w.fullDay(d.day)}</p><span className={d.look ? 'look' : 'ready'}><Eye />{d.look ? w.t('tray.look', { n: d.look }) : w.t('tray.ready')}</span></div></Link>;
}

function Books({ rows }: { rows: Doc[] }) {
  const w = useWords();
  const [find, setFind] = useState('');
  const [kind, setKind] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const parts = find.trim().toLowerCase().split(/\s+/);
  const shown = rows.filter((d) => (!kind || d.kind === kind) && (!from || (d.day ?? '') >= from) && (!to || (d.day ?? '') <= to) && parts.every((p) => `${d.supplier} ${d.number} ${d.total ?? ''}`.toLowerCase().includes(p)));
  const period = new URLSearchParams([...(from ? [['start', from]] : []), ...(to ? [['end', to]] : [])] as [string, string][]).toString();
  return <section className="card"><h2>{w.t('books.title')}</h2>
    <div className="filters"><label className="find"><Search /><input type="search" placeholder={w.t('books.find')} aria-label={w.t('books.find')} value={find} onChange={(e) => setFind(e.target.value)} /></label><select aria-label={w.t('books.kind')} value={kind} onChange={(e) => setKind(e.target.value)}><option value="">{w.t('books.all')}</option><option value="invoice">{w.t('kind.invoice')}</option><option value="note">{w.t('kind.note')}</option></select><input type="date" aria-label={w.t('books.from')} value={from} onChange={(e) => setFrom(e.target.value)} /><input type="date" aria-label={w.t('books.to')} value={to} onChange={(e) => setTo(e.target.value)} /></div>
    {shown.length === 0 ? <p className="soft">{w.t(rows.length ? 'books.nothing' : 'books.empty')}</p> : <ul className="ledger">{shown.map((d) => <li key={d.id}><Link to={`/papers/${d.id}`}><i className={`slip k-${d.kind}`} title={w.t(`kind.${d.kind}`)} /><span><b>{d.supplier}</b><small>{w.t(`kind.${d.kind}`)} {d.number}</small></span><time>{d.day && w.fullDay(d.day)}</time><b className="num">{d.total !== null && w.money(d.total, d.currency)}</b></Link></li>)}</ul>}
    <div className="actions"><a className="btn" href={`/api/export/papers.csv?${period}`}><Download />{w.t('books.papers')}</a><a className="btn" href={`/api/export/rows.csv?${period}`}><Download />{w.t('books.rows')}</a></div></section>;
}

export function Tray() {
  const w = useWords();
  const clerk = useClerk();
  const [hurry, setHurry] = useState(false);
  const list = useApi<Doc[]>('/documents', hurry ? 1500 : 20_000);
  const { busy, run, note } = useAction();
  const coming = list.data?.some((d) => d.state === 'waiting' || d.state === 'reading') ?? false;
  if (coming !== hurry) setHurry(coming);
  return <Loaded from={list}>{(all) => {
    const check = all.filter((d) => d.state === 'check'), reading = all.filter((d) => d.state === 'waiting' || d.state === 'reading'), failed = all.filter((d) => d.state === 'failed');
    return <><Head title={check.length ? w.t('tray.title', { n: check.length }) : w.t('tray.empty')} lead={w.t('tray.lead')} />{clerk && <Letterbox />}
      {reading.length > 0 && <ul className="reading" aria-live="polite">{reading.map((d) => <li key={d.id}><LoaderCircle />{w.t('tray.reading', { name: d.name })}</li>)}</ul>}
      {failed.length > 0 && <ul className="rows card pink">{failed.map((d) => <li key={d.id}><div><b>{d.name}</b><small>{w.error({ code: d.problem ?? 'file.broken', values: ['10'] })}</small></div>{clerk && <button className="btn" disabled={busy} onClick={() => run(async () => { await call('DELETE', `/documents/${d.id}`); })}><Trash2 />{w.t('paper.delete')}</button>}</li>)}</ul>}{note}
      {check.length > 0 && <div className="copies">{check.map((d) => <Sheet key={d.id} d={d} />)}</div>}<Books rows={all.filter((d) => d.state === 'done')} /></>;
  }}</Loaded>;
}
