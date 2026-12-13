import React, { useState, useEffect, useCallback, useRef } from 'react';
import { SearchBar } from '../components/SearchBar';
import { DataTable } from '../components/DataTable';
import { Spinner } from '../components/Spinner';
import { fetchAnnouncements } from '../services/geminiService';
import type { CompanyCandidateGroup, DataItem, FilterConfig } from '../types';
import type { Language, Translation } from '../i18n/locales';

interface MainAppPageProps {
  lang: Language;
  t: Translation;
  onOpenReport?: (path: string) => void;
}

const searchCopy = {
  en: {
    title: 'Search TASE filings',
    scope: 'Find exchange announcements by company, filing type, and date.',
    interpreted: 'Interpreted filters',
    companies: 'Companies',
    filingTypes: 'Filing types',
    from: 'From',
    through: 'Through',
    shown: (count: number) => `Showing ${count} ${count === 1 ? 'result' : 'results'}`,
    refine: 'Try a shorter query, or remove a date or filing type.',
    edit: 'Edit search',
  },
  he: {
    title: 'חיפוש בדיווחי הבורסה',
    scope: 'אפשר לחפש דיווחים לפי חברה, סוג דיווח ותאריך.',
    interpreted: 'הסינון שהוחל',
    companies: 'חברות',
    filingTypes: 'סוגי דיווחים',
    from: 'מתאריך',
    through: 'עד תאריך',
    shown: (count: number) => count === 1 ? 'מוצגת תוצאה אחת' : `מוצגות ${count} תוצאות`,
    refine: 'נסו לנסח חיפוש קצר יותר או להסיר תאריך או סוג דיווח.',
    edit: 'עריכת החיפוש',
  },
};

const MainAppPage: React.FC<MainAppPageProps> = ({ lang, t, onOpenReport }) => {
  const copy = searchCopy[lang];
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const [filteredData, setFilteredData] = useState<DataItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const activeRequest = useRef<AbortController | null>(null);
  const lastOverrides = useRef<{ companies_override?: string[] }>({});
  const [watchlist, setWatchlist] = useState<Set<string>>(new Set<string>());
  const [candidateGroups, setCandidateGroups] = useState<CompanyCandidateGroup[]>([]);
  const [selectedByAlias, setSelectedByAlias] = useState<Record<string, string | null>>({});
  const [lastQuery, setLastQuery] = useState<string>('');
  const [interpretedFilters, setInterpretedFilters] = useState<FilterConfig>({});
  const filterEntries = [
    [copy.companies, interpretedFilters.companyNames?.join(' · ')],
    [copy.filingTypes, interpretedFilters.announcementTypes?.join(' · ')],
    [copy.from, interpretedFilters.startDate],
    [copy.through, interpretedFilters.endDate],
  ];

  const handleToggleWatchlist = useCallback((companyName: string) => {
    setWatchlist((prev) => {
      const next = new Set(prev);
      if (next.has(companyName)) {
        next.delete(companyName);
      } else {
        next.add(companyName);
      }
      return next;
    });
  }, []);

  const runQuery = useCallback(async (query: string, overrides: { companies_override?: string[] } = {}) => {
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    lastOverrides.current = overrides;
    setIsLoading(true);
    setError(null);
    try {
      const { items, filters, diagnostics } = await fetchAnnouncements(query, overrides, controller.signal);
      if (controller.signal.aborted) return;
      setFilteredData(items);
      setCandidateGroups(diagnostics.companyCandidates ?? []);
      setInterpretedFilters(filters);
      setError(diagnostics.error ? 'query' : null);
    } catch {
      if (controller.signal.aborted) return;
      setFilteredData([]);
      setCandidateGroups([]);
      setInterpretedFilters({});
      setError('request');
    } finally {
      if (!controller.signal.aborted) setIsLoading(false);
    }
  }, []);

  const handleSearch = async (query: string) => {
    const trimmed = query.trim();
    setQuery(trimmed);
    setLastQuery(trimmed);
    setSelectedByAlias({});
    setCandidateGroups([]);
    if (!trimmed) {
      activeRequest.current?.abort();
      setFilteredData([]);
      setInterpretedFilters({});
      setError(null);
      setIsLoading(false);
      return;
    }
    await runQuery(trimmed);
  };

  const handleCandidatePick = useCallback(
    async (group: CompanyCandidateGroup, candidate: string | null) => {
      if (!lastQuery) return;
      const nextSelected = { ...selectedByAlias, [group.alias]: candidate };
      setSelectedByAlias(nextSelected);

      // Rebuild the company list: outside this group keep whatever is current,
      // inside it use the chosen issuer (or all candidates for "all").
      const groupSet = new Set(group.candidates);
      const currentCompanies = lastOverrides.current.companies_override ?? interpretedFilters.companyNames ?? [];
      const others = currentCompanies.filter((name) => !groupSet.has(name));
      const chosen = candidate ? [candidate] : group.candidates;
      await runQuery(lastQuery, { companies_override: [...others, ...chosen] });
    },
    [lastQuery, selectedByAlias, interpretedFilters.companyNames, runQuery],
  );

  useEffect(() => () => activeRequest.current?.abort(), []);

  return (
    <main className="max-w-7xl mx-auto p-4 md:p-8">
      <header className="mb-6">
        <h1 className="text-3xl font-bold text-white">{copy.title}</h1>
        <p className="mt-1 text-gray-300">{copy.scope}</p>
      </header>

        <SearchBar lang={lang} query={query} onQueryChange={setQuery} onSearch={handleSearch} inputRef={inputRef} />

        {!isLoading && lastQuery && filterEntries.some(([, value]) => value) && (
          <section className="mt-5 rounded-lg border border-gray-700 bg-gray-800/50 p-4">
            <h2 className="mb-2 text-sm font-semibold text-white">{copy.interpreted}</h2>
            <dl className="flex flex-wrap gap-2 text-sm">
              {filterEntries.map(([label, value]) => value && (
                <div key={label} className="max-w-full rounded-md bg-gray-900 px-2.5 py-1.5">
                  <dt className="inline text-gray-300">{label}{' '}</dt>
                  <dd className="inline font-medium text-white"><bdi>{value}</bdi></dd>
                </div>
              ))}
            </dl>
          </section>
        )}

        {!isLoading && candidateGroups.length > 0 && (
          <div className="mt-4 space-y-3">
            {candidateGroups.map((group) => {
              const selected = selectedByAlias[group.alias] ?? null;
              return (
                <div
                  key={group.alias}
                  className="bg-gray-800/60 border border-gray-700 rounded-lg p-3"
                >
                  <p className="text-sm text-gray-300 mb-2">
                    {t.main.disambiguationTitle(group.alias)}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      aria-pressed={selected === null}
                      onClick={() => handleCandidatePick(group, null)}
                      className={`px-3 py-1 rounded-full text-sm border transition-colors ${
                        selected === null
                          ? 'bg-cyan-600 border-cyan-500 text-white'
                          : 'bg-gray-700 border-gray-600 text-gray-200 hover:bg-gray-600'
                      }`}
                    >
                      {t.main.disambiguationAll}
                    </button>
                    {group.candidates.map((candidate) => (
                      <button
                        key={candidate}
                        type="button"
                        aria-pressed={selected === candidate}
                        onClick={() => handleCandidatePick(group, candidate)}
                        className={`px-3 py-1 rounded-full text-sm border transition-colors ${
                          selected === candidate
                            ? 'bg-cyan-600 border-cyan-500 text-white'
                            : 'bg-gray-700 border-gray-600 text-gray-200 hover:bg-gray-600'
                        }`}
                      >
                        {candidate}
                      </button>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <div className="mt-6" aria-busy={isLoading}>
          {isLoading ? (
            <div className="flex h-40 items-center justify-center" role="status">
              <Spinner t={t.spinner} />
            </div>
          ) : error ? (
            <div role="alert" className="rounded-lg bg-red-900/20 p-4 text-center text-red-300">
              {error === 'query' ? t.main.queryError : t.main.filterError}
              <button type="button" className="ms-3 min-h-9 underline" onClick={() => {
                if (error === 'query') inputRef.current?.focus();
                else void runQuery(lastQuery, lastOverrides.current);
              }}>
                {error === 'query' ? copy.edit : lang === 'he' ? 'נסו שוב' : 'Try again'}
              </button>
            </div>
          ) : lastQuery ? (
            filteredData.length > 0 ? (
              <>
                <p className="mb-3 text-sm text-gray-300" role="status">{copy.shown(filteredData.length)}</p>
                <DataTable
                  data={filteredData}
                  onSearch={handleSearch}
                  onOpenReport={onOpenReport}
                  lang={lang}
                  t={t}
                  watchlist={watchlist}
                  onToggleWatchlist={handleToggleWatchlist}
                />
              </>
            ) : (
              <div className="rounded-lg border border-gray-700 bg-gray-800/50 p-4">
                <div role="status">
                  <p className="font-semibold text-white">{t.main.noResults}</p>
                  <p className="mt-1 text-sm text-gray-300">{copy.refine}</p>
                </div>
                <button type="button" className="mt-2 min-h-9 text-sm font-semibold text-cyan-300 underline" onClick={() => inputRef.current?.focus()}>
                  {copy.edit}
                </button>
              </div>
            )
          ) : null}
        </div>
    </main>
  );
};

export default MainAppPage;
