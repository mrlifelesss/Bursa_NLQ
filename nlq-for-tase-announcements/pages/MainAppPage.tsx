import React, { useState, useEffect, useCallback, useRef } from 'react';
import { SearchBar } from '../components/SearchBar';
import { DataTable } from '../components/DataTable';
import { Spinner } from '../components/Spinner';
import { fetchAnnouncements } from '../services/geminiService';
import type { CompanyCandidateGroup, DataItem } from '../types';
import type { Language, Translation } from '../i18n/locales';

interface MainAppPageProps {
  lang: Language;
  t: Translation;
}

const MainAppPage: React.FC<MainAppPageProps> = ({ lang, t }) => {
  const [filteredData, setFilteredData] = useState<DataItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const activeRequest = useRef<AbortController | null>(null);
  const lastOverrides = useRef<{ companies_override?: string[] }>({});
  const [watchlist, setWatchlist] = useState<Set<string>>(new Set<string>());
  const [candidateGroups, setCandidateGroups] = useState<CompanyCandidateGroup[]>([]);
  const [selectedByAlias, setSelectedByAlias] = useState<Record<string, string | null>>({});
  const [lastQuery, setLastQuery] = useState<string>('');
  const [currentCompanies, setCurrentCompanies] = useState<string[]>([]);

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
      setCurrentCompanies(filters.companyNames ?? []);
      setError(diagnostics.error ? t.main.filterError : null);
    } catch {
      if (controller.signal.aborted) return;
      setFilteredData([]);
      setCandidateGroups([]);
      setError(t.main.filterError);
    } finally {
      if (!controller.signal.aborted) setIsLoading(false);
    }
  }, [t.main.filterError]);

  const handleSearch = async (query: string) => {
    const trimmed = query.trim();
    setLastQuery(trimmed);
    setSelectedByAlias({});
    setCandidateGroups([]);
    if (!trimmed) {
      activeRequest.current?.abort();
      setFilteredData([]);
      setCurrentCompanies([]);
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
      const others = currentCompanies.filter((name) => !groupSet.has(name));
      const chosen = candidate ? [candidate] : group.candidates;
      await runQuery(lastQuery, { companies_override: [...others, ...chosen] });
    },
    [lastQuery, selectedByAlias, currentCompanies, runQuery],
  );

  useEffect(() => () => activeRequest.current?.abort(), []);

  return (
    <div className="max-w-7xl mx-auto p-4 md:p-8">
      <header className="mb-6">
        <h1 className="text-3xl font-bold text-cyan-400">{t.main.title}</h1>
        <p className="text-gray-400 mt-1">{t.main.subtitle}</p>
      </header>

      <main>
        <SearchBar onSearch={handleSearch} />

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

        <div className="mt-6">
          {isLoading ? (
            <div className="flex justify-center items-center h-64">
              <Spinner t={t.spinner} />
            </div>
          ) : error ? (
            <div role="alert" className="rounded-lg bg-red-900/20 p-4 text-center text-red-300">
              {error}
              <button type="button" className="ms-3 underline" onClick={() => runQuery(lastQuery, lastOverrides.current)}>
                {lang === 'he' ? 'נסו שוב' : 'Try again'}
              </button>
            </div>
          ) : lastQuery ? (
            <DataTable
              data={filteredData}
              onSearch={handleSearch}
              lang={lang}
              t={t}
              watchlist={watchlist}
              onToggleWatchlist={handleToggleWatchlist}
            />
          ) : null}
        </div>
      </main>
    </div>
  );
};

export default MainAppPage;
