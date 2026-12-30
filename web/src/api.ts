import { useCallback, useEffect, useRef, useState } from 'react';

export type Role = 'clerk' | 'viewer';
export type Me = { id: number; name: string; email: string; role: Role };
export type State = 'waiting' | 'reading' | 'check' | 'done' | 'failed';
export type Kind = 'invoice' | 'note' | 'other';
export type FieldName = 'supplier' | 'number' | 'date' | 'due' | 'po' | 'currency' | 'net' | 'tax' | 'total';
export type Fields = { supplier: string | null; number: string | null; date: string | null; due: string | null; po: string | null; currency: string | null; net: number | null; tax: number | null; total: number | null };
export type Doc = { id: number; name: string; state: State; problem: string | null; kind: Kind; supplier: string | null; number: string | null; day: string | null; total: number | null; currency: string | null; addedAt: string; addedBy: string; approvedBy: string | null; look: number };
export type Said = { value: string | number | null; sure: number; box: Box | null; page: number; label: string };
export type Box = [number, number, number, number];
export type Row = { text: string; quantity: number | null; price?: number | null; amount?: number | null; box?: Box | null; page?: number; sure?: number };
/** One word on a page: its letters, place and size in page widths, and how surely it was read. */
export type Word = [string, number, number, number, number, number];
export type Page = { number: number; width: number; height: number; words: Word[] };
export type Worry = { code: string; values: string[]; document?: number };
export type Detail = { row: Doc; fields: Fields; said: { kind: Kind; rows: number; fields: Partial<Record<FieldName, Said>> }; rows: Row[]; worries: Worry[]; pages: Page[]; changed: FieldName[] | null; approvedAt: string | null };
export type Order = { po: string; supplier: string | null; state: 'different' | 'noNote' | 'noInvoice' | 'same'; lines: { text: string; billed: number; delivered: number }[]; papers: { id: number; kind: Kind; number: string | null; day: string | null }[]; day: string | null };
export type Supplier = { id: number; name: string; documents: number; hints: Partial<Record<FieldName, string>> };
export type Report = { report: { sheets: number; right: number; rules: number; rows: number; sure: number; sure_wrong: number; alone: number; alone_wrong: number; by_picture: Record<'clean' | 'scan' | 'photo', number>; fields: Record<Exclude<FieldName, 'currency'>, { right: number; rules: number }> }; here: { documents: number; untouched: number; sure: number; sureWrong: number; learned: number; fields: Partial<Record<FieldName, { right: number; all: number }>> } };
export type User = { id: number; email: string; name: string; role: Role; active: boolean };
export type Key = { id: number; name: string; start: string; madeAt: string; usedAt: string | null; revoked: boolean };

/** The server sends a code and values. The page turns them into a sentence in the reader's language. */
export class ApiError extends Error {
  constructor(readonly code: string, readonly values: string[] = []) { super(code); }
}

export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let reply: Response;
  const change = method !== 'GET';
  try {
    reply = await fetch(`/api${path}`, { method, headers: change ? { 'content-type': 'application/json' } : undefined, body: change ? JSON.stringify(body ?? {}) : undefined });
  } catch { throw new ApiError('network'); }
  if (reply.ok) {
    const text = await reply.text();
    if (change) window.dispatchEvent(new Event('data-changed'));
    return (text ? JSON.parse(text) : null) as T;
  }
  if (reply.status === 401) window.dispatchEvent(new Event('signed-out'));
  if (reply.status === 403) throw new ApiError('forbidden');
  if (reply.status === 429) throw new ApiError('tooManyTries');
  if (reply.status >= 500) throw new ApiError('unknown');
  const problem = await reply.json().catch(() => null) as { code?: string; values?: string[] } | null;
  throw new ApiError(problem?.code ?? 'unknown', problem?.values);
}

/** Loads a page's data, and again after every change made here and once a minute for the changes of others. */
export function useApi<T>(path: string | null, every = 60_000) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: ApiError }>({ path });
  const latest = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const mine = ++latest.current;
    try {
      const data = await call<T>('GET', path);
      if (mine === latest.current) setState({ path, data });
    } catch (e) {
      // Keep the last good figures on screen through a short break.
      if (mine === latest.current) setState((s) => (s.path === path && s.data && (e as ApiError).code === 'network' ? s : { path, error: e as ApiError }));
    }
  }, [path]);
  useEffect(() => {
    void load();
    const again = () => { if (!document.hidden) void load(); };
    const timer = setInterval(again, every);
    window.addEventListener('data-changed', again);
    return () => { clearInterval(timer); window.removeEventListener('data-changed', again); latest.current++; };
  }, [load, every]);
  const current = state.path === path ? state : { path, data: undefined, error: undefined };
  return { data: current.data, error: current.error, reload: load };
}


export const asBase64 = (file: Blob) => new Promise<string>((done, fail) => { const r = new FileReader(); r.onload = () => done(String(r.result).split(',')[1] ?? ''); r.onerror = () => fail(new ApiError('file.broken')); r.readAsDataURL(file); });
