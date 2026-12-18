import { useEffect, useState } from 'react';
import type { MouseEvent, ReactNode } from 'react';
import { Spinner } from '../components/Spinner';
import type { Language } from '../i18n/locales';
import { ApiError, apiFetch } from '../services/api';
import { appendPage, legacyPage, marker, mayaSource, previewPath } from './catalog';
import type { Filters, Preview, PreviewCatalog, Sort } from './catalog';
import { copy } from './copy';

type ReportRoute = { formSlug: string; pageId: string };
type ReportDetail = Preview & {
  has_pdf: boolean;
  edu_note?: { text: string } | null;
  payload: {
    tier1_one_liner?: string | null;
    tier2?: { summary_text?: string | null; educational_narrative?: string | null } | null;
    tier3_professional_analysis?: string | null;
  };
};
type Props = {
  lang: Language;
  active: boolean;
  report?: ReportRoute;
  backPath: string;
  signedIn: boolean;
  onSignIn: () => void;
  onNavigate?: (path: string) => void;
  onBackFromReport: () => void;
};
type Copy = (typeof copy)[Language];
type Resource<T> = { data?: T; error?: unknown };

const cardClass = 'rounded-xl border border-gray-700 bg-gray-800/60 p-5 sm:p-6';
const inputClass = 'mt-1 w-full rounded-lg border border-gray-600 bg-gray-900 px-3 py-2 text-gray-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan-400';
const linkClass = 'font-semibold text-cyan-300 underline underline-offset-4 hover:text-cyan-100';
const buttonClass = 'inline-flex rounded-lg bg-cyan-400 px-4 py-2 font-semibold text-gray-950 hover:bg-cyan-300 disabled:opacity-60';
const dateClass = 'text-sm text-gray-300';


function reportPath(formSlug: string, pageId: string) {
  return `/reports/${encodeURIComponent(formSlug)}/${encodeURIComponent(pageId)}`;
}

function usePortfolioData<T>(path: string, member = false, enabled = true) {
  const [request, setRequest] = useState(0);
  const [result, setResult] = useState<Resource<T> & { path?: string }>({});

  useEffect(() => {
    if (!enabled) {
      setResult({});
      return;
    }
    const controller = new AbortController();
    apiFetch(path, { signal: controller.signal }, { member })
      .then((response) => response.json() as Promise<T>)
      .then((data) => { if (!controller.signal.aborted) setResult({ path, data }); })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setResult({ path, error });
      });
    return () => controller.abort();
  }, [enabled, member, path, request]);

  const retry = () => {
    setResult({});
    setRequest((current) => current + 1);
  };
  return { ...(result.path === path ? result : {}), retry };
}

function InternalLink({ path, navigate, className, children }: {
  path: string; navigate?: Props['onNavigate']; className?: string; children: ReactNode;
}) {
  const onClick = (event: MouseEvent<HTMLAnchorElement>) => {
    if (navigate && event.button === 0 && !event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
      event.preventDefault();
      navigate(path);
    }
  };
  return <a className={className} href={path} onClick={onClick}>{children}</a>;
}

function Loading({ text }: { text: string }) {
  return <div className="py-12" role="status"><Spinner t={text} /></div>;
}

function ErrorNotice({ message, retryLabel, retry }: { message: string; retryLabel: string; retry: () => void }) {
  return (
    <div className={`${cardClass} space-y-3`} role="alert">
      <p>{message}</p>
      <button className={buttonClass} onClick={retry}>{retryLabel}</button>
    </div>
  );
}

function CatalogDates({ catalog, lang }: { catalog: PreviewCatalog; lang: Language }) {
  const { earliest_filing_date: earliest, latest_filing_date: latest, published_at: published } = catalog;
  if ((!earliest || !latest) && !published) return null;

  const t = copy[lang];
  const locale = lang === 'he' ? 'he-IL' : 'en-GB';
  const filingDate = new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeZone: 'UTC' });
  const publishDate = new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeZone: 'Asia/Jerusalem' });
  return (
    <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-gray-300">
      {earliest && latest && (
        <div className="flex flex-wrap gap-x-2">
          <dt>{t.filingDateRange}</dt>
          <dd className="font-medium text-gray-100">
            <bdi>{filingDate.formatRange(new Date(earliest), new Date(latest))}</bdi>
          </dd>
        </div>
      )}
      {published && (
        <div className="flex flex-wrap gap-x-2">
          <dt>{t.publishedDate}</dt>
          <dd className="font-medium text-gray-100">
            <time dateTime={published}><bdi>{publishDate.format(new Date(published))}</bdi></time>
          </dd>
        </div>
      )}
    </dl>
  );
}

export default function PortfolioPage({ lang, active, report, backPath, signedIn, onSignIn, onNavigate, onBackFromReport }: Props) {
  const t = copy[lang];
  const path = report ? '/portfolio/previews?' + new URLSearchParams({
    form_slug: report.formSlug, page_id: report.pageId, limit: '1',
  }) : '';
  const { data, error, retry } = usePortfolioData<PreviewCatalog>(path, false, active && !!report);
  const preview = report && data?.reports.find((item) =>
    item.form_slug === report.formSlug && item.page_id === report.pageId);

  return (
    <main hidden={!active} className="mx-auto max-w-6xl space-y-6 px-4 py-8 sm:px-6 sm:py-12">
      {report ? (
        <InternalLink path={backPath} navigate={onBackFromReport} className={linkClass}>{backPath === '/search' ? t.backToSearch : t.back}</InternalLink>
      ) : (
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-2">
            <h1 className="text-3xl font-bold text-white sm:text-4xl">{t.heading}</h1>
          </div>
          <InternalLink path={signedIn ? '/search' : '/login?returnTo=%2Fsearch'} navigate={onNavigate} className={buttonClass}>
            {signedIn ? t.ask : t.signInToSearch}
          </InternalLink>
        </header>
      )}
      <div hidden={Boolean(report)}>
        <ReportsList active={active && !report} lang={lang} navigate={onNavigate} />
      </div>
      {!active || !report ? null : error instanceof ApiError && error.status === 404 ? (
        <p className={cardClass} role="status">{t.missing}</p>
      ) : error ? (
        <ErrorNotice message={t.loadError} retryLabel={t.retry} retry={retry} />
      ) : !data ? (
        <Loading text={t.loading} />
      ) : !preview ? (
        <p className={cardClass} role="status">{t.missing}</p>
      ) : (
        <>
          <article className={cardClass}>
            <ReportHeading t={t} report={preview} titleTag="h1" />
            {preview.tier1_one_liner && preview.tier1_one_liner !== reportTitle(preview) && (
              <section className="mt-4">
                <h2 className="text-sm font-semibold text-cyan-300">{t.preview}</h2>
                <HebrewText>{preview.tier1_one_liner}</HebrewText>
              </section>
            )}
          </article>
          {signedIn ? (
            <MemberReport key={`${data.release}:${preview.form_slug}:${preview.page_id}`} report={preview} t={t} />
          ) : (
            <div className={cardClass}>
              <p className="mb-3 text-gray-200">{t.lockedBenefits}</p>
              <button className={buttonClass} onClick={onSignIn}>{t.unlock}</button>
            </div>
          )}
        </>
      )}
    </main>
  );
}

function useCatalog(active: boolean, { query, company, form, sort }: Filters) {
  const [result, setResult] = useState<{ catalog: PreviewCatalog; filters: string }>();
  const [error, setError] = useState<unknown>();
  const [loading, setLoading] = useState(true);
  const [next, setNext] = useState<PreviewCatalog>();
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const offset = next?.reports.length ?? 0;
    const filters = { query, company, form, sort };
    setError(undefined);
    setLoading(true);
    const load = async () => {
      const path = previewPath(filters, offset, next?.release);
      const response = await apiFetch(path, { signal: controller.signal });
      const data: PreviewCatalog = await response.json();
      if (controller.signal.aborted) return;
      const page = data.total === undefined ? legacyPage(data, filters, offset) : data;
      if (next && next.release !== page.release) {
        setNext(undefined);
        return;
      }
      setResult({ catalog: next ? appendPage(next, page, offset) : page, filters: previewPath(filters, 0) });
      setLoading(false);
    };
    load().catch((reason) => {
      if (controller.signal.aborted) return;
      if (next && reason instanceof ApiError && reason.status === 409) {
        setNext(undefined);
        return;
      }
      setLoading(false);
      setError(reason);
    });
    return () => controller.abort();
  }, [active, query, form, company, sort, next, attempt]);

  const matches = result?.filters === previewPath({ query, company, form, sort }, 0);
  return { catalog: result?.catalog, matches, loading, error, setNext, retry: () => setAttempt((n) => n + 1) };
}

function ReportsList({ active, lang, navigate }: { active: boolean; lang: Language; navigate?: Props['onNavigate'] }) {
  const t = copy[lang];
  const [query, setQuery] = useState('');
  const [form, setForm] = useState('');
  const [company, setCompany] = useState('');
  const [sort, setSort] = useState<Sort>('newest');
  const [search, setSearch] = useState('');
  const { catalog, loading, error, matches, setNext, retry } = useCatalog(active, { query: search, form, company, sort });
  useEffect(() => {
    if (search === query) return;
    const timer = window.setTimeout(() => {
      setSearch(query);
      setNext(undefined);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search, query, setNext]);
  const { companies = [], forms = [], total = 0, reports = [] } = catalog ?? {};
  const busy = loading || search !== query;

  const reset = () => {
    setQuery('');
    setSearch('');
    setForm('');
    setCompany('');
    setSort('newest');
    setNext(undefined);
  };
  const number = new Intl.NumberFormat(lang);

  return (
    <div className="space-y-6">
      {catalog && <CatalogDates catalog={catalog} lang={lang} />}
      <section aria-label={t.filters} className={`${cardClass} grid gap-4 sm:grid-cols-2 lg:grid-cols-4`}>
        <label>
          {t.query}
          <input className={inputClass} type="search" maxLength={256} dir="auto" value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
        <label>
          {t.company}
          <select className={inputClass} value={company} onChange={(event) => { setCompany(event.target.value); setNext(undefined); }}>
            <option value="">{t.allCompanies}</option>
            {companies.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
        <label>
          {t.form}
          <select className={inputClass} value={form} onChange={(event) => { setForm(event.target.value); setNext(undefined); }}>
            <option value="">{t.allForms}</option>
            {forms.map((code) => <option key={code}>{code}</option>)}
          </select>
        </label>
        <label>
          {t.sort}
          <select className={inputClass} value={sort} onChange={(event) => { setSort(event.target.value as Sort); setNext(undefined); }}>
            <option value="newest">{t.newest}</option>
            <option value="oldest">{t.oldest}</option>
            <option value="company">{t.company}</option>
          </select>
        </label>
      </section>
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-gray-300" role="status">{busy ? t.loading : matches && t.count(number.format(total))}</p>
        {(query || company || form || sort !== 'newest') && <button className={linkClass} onClick={reset}>{t.reset}</button>}
      </div>
      {error && <ErrorNotice message={t.loadError} retryLabel={t.retry} retry={retry} />}
      {!matches ? null : total === 0 ? <p className={cardClass}>{catalog?.catalog_total ? t.noMatch : t.noReports}</p> : (
        <ul className="grid gap-4 md:grid-cols-2">
          {reports.map((item) => (
            <li key={`${item.form_slug}:${item.page_id}`}>
              <article className={`${cardClass} flex h-full flex-col`}>
                <ReportHeading t={t} report={item} titleTag="h2" />
                {item.tier1_one_liner && item.tier1_one_liner !== reportTitle(item) && <HebrewText>{item.tier1_one_liner}</HebrewText>}
                <div className="mt-auto pt-3">
                  <InternalLink className={linkClass} path={reportPath(item.form_slug, item.page_id)} navigate={navigate}>
                    {t.open} <span className="sr-only">{item.company} {item.page_id}</span>
                  </InternalLink>
                </div>
              </article>
            </li>
          ))}
        </ul>
      )}
      {matches && !error && reports.length < total && (
        <button className={buttonClass} disabled={busy} onClick={() => setNext(catalog)}>{busy ? t.loading : t.more}</button>
      )}
    </div>
  );
}

function HebrewText({ children }: { children: ReactNode }) {
  return <p className="mt-2 whitespace-pre-wrap text-start leading-7 text-gray-100" dir="rtl" lang="he">{children}</p>;
}

function reportTitle(report: Preview) {
  return report.title || report.tier1_one_liner || report.company || report.report_id;
}

function ReportHeading({ report, titleTag: Heading, t }: { t: Copy; report: Preview; titleTag: 'h1' | 'h2' }) {
  const title = reportTitle(report);
  const dot = marker(report.colour);
  return (
    <>
      <Heading className={`break-words font-bold text-white ${Heading === 'h1' ? 'text-2xl sm:text-3xl' : 'text-lg'}`} dir="auto" lang="he">{title}</Heading>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        {dot && (
          <span className="inline-flex items-center gap-1.5 text-xs text-gray-200">
            <span aria-hidden="true" className="h-3 w-3 rounded-full border-2"
              style={{ borderColor: dot.hex, backgroundColor: report.colour_unsure ? 'transparent' : dot.hex }} />
            {t.colours[dot.name]}{report.colour_unsure && ` (${t.unsure})`}
          </span>
        )}
        {report.company && report.company !== title && <bdi className="break-words text-sm font-medium text-gray-200">{report.company}</bdi>}
        <bdi className="rounded bg-cyan-950 px-2 py-1 font-mono text-xs text-cyan-200">{report.form_type}</bdi>
        <bdi dir="ltr" className="font-mono text-xs text-gray-300">{report.report_id}</bdi>
        {(report.date_display || report.date_iso) && (
          <time className={dateClass} dateTime={report.date_iso ?? undefined} dir="ltr">{report.date_display || report.date_iso}</time>
        )}
      </div>
    </>
  );
}

function MemberReport({ report, t }: { report: Preview; t: Copy }) {
  const path = `/portfolio${reportPath(report.form_slug, report.page_id)}`;
  const { data, error, retry } = usePortfolioData<ReportDetail>(path, true);
  if (error) return <ErrorNotice message={error instanceof ApiError && error.status === 404 ? t.missing : t.detailError} retryLabel={t.retry} retry={retry} />;
  if (!data) return <Loading text={t.loadingDetail} />;

  const { tier2, tier3_professional_analysis: analysis } = data.payload;
  const reportId = data.report_id.replace(/^H(?=\d)/i, '');
  const mayaUrl = 'maya_html_url' in data ? mayaSource(data.maya_html_url)
    : /^\d+$/.test(reportId) ? `https://maya.tase.co.il/he/reports/companies/${reportId}` : undefined;
  const mayaPdf = mayaSource(data.maya_pdf_url);
  const context = data.edu_note?.text || tier2?.educational_narrative;
  const isDatabaseReport = 'colour' in data;
  return (
    <>
      {(mayaUrl || mayaPdf || data.has_pdf) && (
        <section className={cardClass}>
          <h2 className="mb-3 text-lg font-semibold text-white">{t.source}</h2>
          <div className="flex flex-wrap gap-4">
            {mayaUrl && <a href={mayaUrl} className={linkClass} target="_blank" rel="noreferrer">{t.maya}</a>}
            {mayaPdf && <a href={mayaPdf} className={linkClass} target="_blank" rel="noreferrer">{t.mayaPdf}</a>}
          </div>
          {data.has_pdf && <ReportPdf path={`${path}/pdf`} t={t} />}
        </section>
      )}
      {tier2?.summary_text && <SummarySection label={t.summary}>{tier2.summary_text}</SummarySection>}
      {context && (isDatabaseReport ? (
        <section className="rounded-xl border border-cyan-800 bg-cyan-950/50 p-5 sm:p-6">
          <h2 className="text-lg font-semibold text-cyan-200"><span aria-hidden="true">🎓 </span>{t.context}</h2>
          <HebrewText>{context}</HebrewText>
        </section>
      ) : <SummarySection label={t.context}>{context}</SummarySection>)}
      {analysis && (isDatabaseReport ? (
        <details className={cardClass}>
          <summary className="cursor-pointer rounded py-2 text-lg font-semibold text-cyan-300 hover:text-cyan-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan-400">
            {t.analysis}
          </summary>
          <HebrewText>{analysis}</HebrewText>
        </details>
      ) : <SummarySection label={t.analysis}>{analysis}</SummarySection>)}
      {!tier2?.summary_text && !context && !analysis && <p className={cardClass}>{t.noDetail}</p>}
    </>
  );
}

function SummarySection({ label, children }: { label: string; children: string }) {
  return (
    <section className={cardClass}>
      <h2 className="text-lg font-semibold text-cyan-300">{label}</h2>
      <HebrewText>{children}</HebrewText>
    </section>
  );
}

function ReportPdf({ path, t }: { path: string; t: Copy }) {
  const [started, setStarted] = useState(false);
  const { data, error, retry } = usePortfolioData<{ url: string }>(path, true, started);
  const loading = started && !data && !error;
  return (
    <div className="mt-4 space-y-3">
      <button className={buttonClass} disabled={loading} onClick={started ? retry : () => setStarted(true)}>
        {loading ? t.loadingPdf : data ? t.reloadPdf : t.viewPdf}
      </button>
      {error && <p role="alert">{t.pdfError}</p>}
      {data && (
        <>
          <p><a href={data.url} className={linkClass} target="_blank" rel="noreferrer">{t.openPdf}</a></p>
          <iframe src={data.url} title={t.pdfTitle} className="h-[65vh] w-full rounded-lg bg-white" />
        </>
      )}
    </div>
  );
}
