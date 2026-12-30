import { readdirSync, readFileSync } from 'node:fs';
import { expect, test } from 'vitest';
import type { Word } from './api';
import { messages } from './messages';
import { asAmount, asDate, picked } from './values';

const holes = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
const read = (dir: string, end: RegExp) => readdirSync(dir, { recursive: true, encoding: 'utf8' }).filter((f) => end.test(f)).map((f) => readFileSync(`${dir}/${f}`, 'utf8')).join('\n');

test('both languages fill in the same values, and Bangla is written in Bangla', () => {
  for (const [key, [en, bn]] of Object.entries(messages)) { expect(holes(bn), key).toEqual(holes(en)); if (key !== 'common.language') expect(bn, key).toMatch(/[\u0980-\u09ff]/); }
});

test('every rule the server can break has a sentence', () => {
  const source = read('../paper_tray', /\.py$/);
  const codes = [...source.matchAll(/RuleError\(\s*"([\w.]+)"/g)].map((m) => m[1]!).concat([...source.matchAll(/missing\("(\w+)"\)/g)].map((m) => `notFound.${m[1]}`), [...source.matchAll(/text\([^"\n]*"(\w+\.\w+)"\)/g)].map((m) => m[1]!), ['supplier', 'number', 'date', 'total', 'currency'].map((n) => `need.${n}`));
  expect(codes.length).toBeGreaterThan(35);
  for (const code of codes) expect(messages, code).toHaveProperty([`error.${code}`]);
  for (const [, code] of source.matchAll(/(?:say\(|"code": )"(\w+)"/g)) if (!['contentType', 'input'].includes(code!)) expect(messages, code).toHaveProperty([`worry.${code}`]);
});

test('no sentence is left over', () => {
  const pages = read('src', /\.tsx?$/).replace(/export const messages[\s\S]*?as const satisfies/, '');
  expect(Object.keys(messages).filter((key) => !/^(error|role|kind|field|worry|order|land)\./.test(key) && !pages.includes(`'${key}'`))).toEqual([]);
});

test('clicked words are read as on the server', () => {
  // The same cases as in tests/test_words.py, so that the two cannot drift apart.
  const cases = readFileSync('../tests/test_words.py', 'utf8');
  const amounts = [...cases.matchAll(/\("([^"]*)", (-?[\d.]+|None)\)/g)], days = [...cases.matchAll(/\("([^"]*)", (?:"(\d{4}-\d\d-\d\d)"|None)\)/g)].filter((m) => /20|\/|\./.test(m[1]!) && !/^[\d.,€-]+$/.test(m[1]!) );
  expect(amounts.length).toBeGreaterThan(14);
  for (const [, text, value] of amounts) if (!/\d\/\d|Tel/.test(text!)) expect(asAmount(text!), text).toBe(value === 'None' ? null : Number(value));
  for (const [, text, value] of days.filter((m) => m[2] || /\d\/\d|Tel/.test(m[1]!))) expect(asDate(text!), text).toBe(value ?? null);
});

test('a click takes the words that belong together', () => {
  const words: Word[] = [['Date:', 0.1, 0.1, 0.04, 0.012, 1], ['Mar', 0.2, 0.1, 0.03, 0.012, 1], ['5,', 0.235, 0.101, 0.015, 0.012, 1], ['2026', 0.255, 0.1, 0.035, 0.012, 1], ['Tk', 0.6, 0.1, 0.02, 0.012, 1], ['1,250.00', 0.625, 0.1, 0.06, 0.012, 1]];
  expect(picked(words, 2, 'date')).toBe('2026-03-05');
  expect(picked(words, 5, 'amount')).toBe(1250);
  expect(picked(words, 1, 'text')).toBe('Mar 5, 2026');
  expect(picked(words, 0, 'date')).toBe(null);
});
