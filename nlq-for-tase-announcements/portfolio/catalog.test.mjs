import test from 'node:test';
import assert from 'node:assert/strict';
import { appendPage, legacyPage, marker, mayaSource, previewPath } from './catalog.ts';

const filters = { query: 'A & B', company: 'Example + Co', form: 'tase_notice', sort: 'oldest' };
test('page requests preserve special characters and pin follow-up pages to their release', () => {
  const page = new URL(previewPath(filters, 30, 'abc'), 'https://example.org');
  assert.equal(page.pathname, '/portfolio/previews');
  assert.deepEqual(Object.fromEntries(page.searchParams), {
    offset: '30', limit: '30', q: filters.query, form: filters.form, company: filters.company,
    sort: 'oldest', release: 'abc',
  });
  assert.ok(!previewPath(filters, 0, 'abc').includes('release='));
});

test('load more preserves options and never combines two releases or repeats a page', () => {
  const first = { release: 'a', reports: [1], companies: ['Test'], forms: ['A'] };
  const page = { release: 'a', reports: [2] };
  const combined = appendPage(first, page, 1);
  assert.deepEqual(combined, { ...first, reports: [1, 2] });
  assert.throws(() => appendPage(combined, page, 1));
  assert.throws(() => appendPage(first, { ...page, release: 'b' }, 1));
});

test('legacy catalogs still filter, sort, and page', () => {
  const reports = Array.from({length: 33}, (_, i) => ({
    report_id: String(i), title: i === 0 ? 'Other' : 'b & a',
    form_type: filters.form, company: filters.company, date_iso: String(2000 + i),
  })).reverse();
  const page = legacyPage({ release: 'a', reports }, filters, 30);
  assert.equal(page.total, 32);
  assert.deepEqual(page.reports.map(r => r.report_id), ['31', '32']);
});

test('only direct HTTPS MAYA file URLs are shown', () => {
  const source = 'https://mayafiles.tase.co.il/test.pdf';
  assert.equal(mayaSource(source), source);
  for (const value of [null, 'javascript:void(0)', 'blob:' + source, 'http://mayafiles.tase.co.il/',
    'https://mayafiles.tase.co.il.bad/', 'https://user@mayafiles.tase.co.il/']) {
    assert.equal(mayaSource(value), undefined);
  }
});

test('markers are limited to three specified colours', () => {
  assert.deepEqual(['red','green','yellow'].map(c => marker(c).hex), ['#d93025','#1e8e3e','#f2b600']);
  for (const c of ['grey', null, undefined, 'unknown']) assert.equal(marker(c), undefined);
});
