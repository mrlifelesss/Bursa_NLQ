import React from 'react';
import type { Language, Translation } from '../i18n/locales';
import { pagePaths, type Page } from '../routes';

interface HeaderProps {
  currentPage?: Page;
  onNavigate: (page: Page) => void;
  lang: Language;
  setLang: (lang: Language) => void;
  t: Translation['header'];
  isAuthenticated: boolean;
  onLogout: () => void;
}

export function Header({ currentPage, onNavigate, lang, setLang, t, isAuthenticated, onLogout }: HeaderProps) {
  const hebrew = lang === 'he';
  const links: { page: Page; label: string }[] = [
    { page: 'landing', label: hebrew ? 'דיווחים' : 'Reports' },
    { page: 'product', label: hebrew ? 'חיפוש' : 'Search' },
    { page: 'about', label: t.about },
  ];
  const follow = (event: React.MouseEvent<HTMLAnchorElement>, page: Page) => {
    if (event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      onNavigate(page);
    }
  };

  return (
    <header className="sticky top-0 z-50 border-b border-gray-700 bg-gray-950/95">
      <nav aria-label={hebrew ? 'ניווט ראשי' : 'Main navigation'} className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3 sm:px-8">
        <a href="/" onClick={(event) => follow(event, 'landing')} className="text-lg font-bold text-white">
          {t.logo} <span className="text-cyan-400">NLQ</span>
        </a>
        <div className="order-last flex basis-full gap-1 sm:order-none sm:basis-auto">
          {links.map(({ page, label }) => (
            <a
              key={page}
              href={pagePaths[page]}
              onClick={(event) => follow(event, page)}
              aria-current={currentPage === page ? 'page' : undefined}
              className={`rounded-md px-3 py-2 text-sm ${currentPage === page ? 'bg-gray-800 text-white' : 'text-gray-300 hover:bg-gray-800'}`}
            >
              {label}
            </a>
          ))}
        </div>
        <div className="ms-auto flex items-center gap-3 text-sm">
          <button type="button" className="rounded px-2 py-1 text-gray-300 hover:text-white" onClick={() => setLang(hebrew ? 'en' : 'he')} lang={hebrew ? 'en' : 'he'}>
            {hebrew ? 'English' : 'עברית'}
          </button>
          {isAuthenticated
            ? <button type="button" onClick={onLogout} className="rounded px-2 py-1 text-gray-300 hover:text-white">{t.logout}</button>
            : <a href="/login" onClick={(event) => follow(event, 'login')} className="rounded-md bg-cyan-500 px-3 py-2 font-semibold text-gray-950">{t.login}</a>}
        </div>
      </nav>
    </header>
  );
}
