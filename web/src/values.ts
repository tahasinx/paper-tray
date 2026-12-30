import type { Word } from './api';

/** The same reading of dates and amounts as on the server, for words that somebody clicks on the page. */
const months = 'jan feb mar apr may jun jul aug sep oct nov dec'.split(' ');
export function asDate(text: string): string | null {
  const t = text.trim().replace(/^[\s.,:;|]+|[\s.,:;|]+$/g, '').toLowerCase();
  let m: RegExpMatchArray | null, y = 0, mo = 0, d = 0;
  if ((m = t.match(/^(20\d\d)[-/.](\d{1,2})[-/.](\d{1,2})$/))) [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  else if ((m = t.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](20\d\d|\d\d)$/))) { y = Number(m[3]) % 100 + 2000; [d, mo] = Number(m[2]) > 12 ? [Number(m[2]), Number(m[1])] : [Number(m[1]), Number(m[2])]; }
  else if ((m = t.match(/^(\d{1,2})(?:st|nd|rd|th)?[-\s.]*([a-z]{3,9})[-\s.,]*(20\d\d)$/))) [y, mo, d] = [Number(m[3]), months.indexOf(m[2]!.slice(0, 3)) + 1, Number(m[1])];
  else if ((m = t.match(/^([a-z]{3,9})[\s.]*(\d{1,2})(?:st|nd|rd|th)?[\s,.]+(20\d\d)$/))) [y, mo, d] = [Number(m[3]), months.indexOf(m[1]!.slice(0, 3)) + 1, Number(m[2])];
  const day = new Date(Date.UTC(y, mo - 1, d));
  return y && mo && day.getUTCMonth() === mo - 1 && day.getUTCDate() === d ? day.toISOString().slice(0, 10) : null;
}
export function asAmount(text: string): number | null {
  const t = text.trim().replace(/^(eur|usd|gbp|bdt|tk\.?|[€$£৳])\s*|\s*(eur|usd|gbp|bdt|tk\.?|[€$£৳]|\/-)$/gi, '').replace(/^[ .,:;|]+|[ .,:;|]+$/g, '');
  if (!/^(-?\d{1,3}(?:(?:,\d\d)*[,. '’]\d{3})+(?:[.,]\d{1,2})?|-?\d+(?:[.,]\d{1,3})?)$/.test(t)) return null;
  let digits = t.replace(/[ '’]/g, '');
  const cut = Math.max(digits.lastIndexOf(','), digits.lastIndexOf('.'));
  if (cut >= 0) {
    const mark = digits[cut]!;
    digits = digits.length - cut - 1 === 3 && new Set(digits.match(/[.,]/g)).size === 1 && !/^-?0/.test(digits) ? digits.replaceAll(mark, '') : `${digits.slice(0, cut).replace(/[.,]/g, '')}.${digits.slice(cut + 1)}`;
  }
  return Number(digits);
}

/** A clicked word, or the words around it on its line that together make a date, an amount or a name. */
export function picked(words: Word[], at: number, what: 'date' | 'amount' | 'text' | 'code'): string | number | null {
  const [text, x, y, , h] = words[at]!;
  if (what === 'code') return text.replace(/^[\s:;,.#|()]+|[\s:;,.|()]+$/g, '');
  const line = words.filter((w) => Math.abs(w[2] + w[4] / 2 - y - h / 2) < 0.6 * Math.max(Math.min(w[4], h), 0.006)).sort((a, b) => a[1] - b[1]);
  const me = line.findIndex((w) => w[1] === x);
  const near = (i: number) => line[i + 1]![1] - line[i]![1] - line[i]![3] < 1.3 * Math.max(line[i]![4], line[i + 1]![4]);
  if (what === 'text') { let [a, b] = [me, me]; while (a > 0 && near(a - 1)) a--; while (b < line.length - 1 && near(b)) b++; return line.slice(a, b + 1).map((w) => w[0]).join(' ').trim(); }
  for (const size of what === 'date' ? [4, 3, 2, 1] : [3, 2, 1]) for (let a = Math.max(0, me - size + 1); a <= me; a++) {
    if (a + size > line.length || Array.from({ length: size - 1 }, (_, k) => near(a + k)).includes(false)) continue;
    const found = (what === 'date' ? asDate : asAmount)(line.slice(a, a + size).map((w) => w[0]).join(' '));
    if (found !== null) return found;
  }
  return null;
}
