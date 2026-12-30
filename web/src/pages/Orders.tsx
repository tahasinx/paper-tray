import { CircleCheck, CircleX, FileQuestionMark, Truck } from 'lucide-react';
import { Link } from 'react-router';
import { useApi, type Order } from '../api';
import { Head, Loaded, Tag, useWords } from '../ui';

const looks = { different: ['bad', CircleX], noNote: ['warn', Truck], noInvoice: ['plain', FileQuestionMark], same: ['good', CircleCheck] } as const;
export function Orders() {
  const w = useWords();
  const list = useApi<Order[]>('/orders');
  return <><Head title={w.t('order.title')} lead={w.t('order.lead')} /><Loaded from={list}>{(rows) => rows.length === 0 ? <p className="empty">{w.t('order.none')}</p> : <ul className="orders">{rows.map((o) => {
    const [tone, icon] = looks[o.state];
    const both = o.state === 'same' || o.state === 'different';
    return <li key={`${o.po}${o.supplier}`} className="card"><div className="card-top"><h2>{o.po}<small>{o.supplier}</small></h2><Tag tone={tone} icon={icon}>{w.t(`order.${o.state}`)}</Tag></div>
      <div className="scroll"><table><thead><tr><th>{w.t('paper.rows')}</th><th className="num">{w.t('order.delivered')}</th><th className="num">{w.t('order.billed')}</th></tr></thead><tbody>{o.lines.map((l) => { const off = both && Math.abs(l.billed - l.delivered) > 0.001; return <tr key={l.text}><td>{l.text}</td><td className="num">{o.state === 'noNote' ? '–' : w.exact(l.delivered)}</td><td className={`num ${off ? 'bad' : ''}`}>{o.state === 'noInvoice' ? '–' : w.exact(l.billed)}{off && <small className="bad">{w.t(l.billed > l.delivered ? 'order.more' : 'order.less', { n: Math.abs(l.billed - l.delivered) })}</small>}</td></tr>; })}</tbody></table></div>
      <p className="papers-of">{o.papers.map((p) => <Link key={p.id} to={`/papers/${p.id}`}><i className={`slip k-${p.kind}`} />{w.t(`kind.${p.kind}`)} {p.number}</Link>)}</p></li>;
  })}</ul>}</Loaded></>;
}
