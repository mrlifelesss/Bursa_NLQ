export type Preview = {
  colour?: string | null;
  colour_unsure?: boolean;
  maya_html_url?: string | null;
  maya_pdf_url?: string | null;
  report_id: string;
  page_id: string;
  form_slug: string;
  form_type: string;
  company: string | null;
  title: string | null;
  date_iso: string | null;
  date_display: string | null;
  tier1_one_liner: string | null;
};
export type PreviewCatalog = {
  total?: number;
  catalog_total?: number;
  forms?: string[];
  companies?: string[];
  release: string;
  published_at?: string | null;
  earliest_filing_date?: string | null;
  latest_filing_date?: string | null;
  reports: Preview[];
};
export type Sort = 'newest' | 'oldest' | 'company';
const normalize = (value: string) => value.normalize('NFKC').toLocaleLowerCase();

export const pageSize = 30;
export type Filters = { query: string; form: string; company: string; sort: Sort };

export function previewPath({ query, form, company, sort }: Filters, offset: number, release?: string) {
  const params = new URLSearchParams({ offset: String(offset), limit: String(pageSize), sort });
  if (query) params.set('q', query);
  if (form) params.set('form', form);
  if (company) params.set('company', company);
  if (offset && release) params.set('release', release);
  return `/portfolio/previews?${params}`;
}

// A pre-pagination API ignores query parameters and returns the complete archive.
export function legacyPage(catalog: PreviewCatalog, { query, form, company, sort }: Filters, offset: number) {
  const { reports } = catalog;
  const companies = [...new Set(reports.map((item) => item.company)
    .filter((name): name is string => Boolean(name)))].sort((a, b) => a.localeCompare(b, 'he'));
  const forms = [...new Set(reports.map((item) => item.form_type))].sort((a, b) => a.localeCompare(b, 'he'));

  const words = normalize(query).trim().split(/\s+/).filter(Boolean);
  const filtered = reports.filter((item) => {
    if ((form && item.form_type !== form) || (company && item.company !== company)) return false;
    const text = normalize([item.company, item.report_id, item.page_id, item.form_type, item.title, item.tier1_one_liner].join(' '));
    return words.every((word) => text.includes(word));
  }).sort((a, b) => {
    if (sort === 'company') {
      const byCompany = (a.company ?? '').localeCompare(b.company ?? '', 'he');
      if (byCompany) return byCompany;
    }
    if (!a.date_iso || !b.date_iso) return Number(Boolean(b.date_iso)) - Number(Boolean(a.date_iso));
    return (sort === 'oldest' ? 1 : -1) * a.date_iso.localeCompare(b.date_iso);
  });
  return { ...catalog, companies, forms, total: filtered.length, catalog_total: reports.length,
    reports: filtered.slice(offset, offset + pageSize) };
}

export function appendPage(previous: PreviewCatalog, page: PreviewCatalog, offset: number) {
  if (!offset) return page;
  if (previous.release !== page.release || previous.reports.length !== offset) {
    throw new Error('Catalog changed while paging');
  }
  return { ...previous, ...page, reports: previous.reports.concat(page.reports) };
}

export function mayaSource(value?: string | null) {
  if (!value) return;
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && url.host === 'mayafiles.tase.co.il' && !url.username && !url.password) return url.href;
  } catch {
    return;
  }
}

const colours = { green: '#1e8e3e', yellow: '#f2b600', red: '#d93025' };
export function marker(colour?: string | null) {
  if (colour === 'green' || colour === 'yellow' || colour === 'red') {
    return { name: colour, hex: colours[colour] } as const;
  }
}
