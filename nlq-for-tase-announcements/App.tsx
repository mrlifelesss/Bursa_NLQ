import React, { useCallback, useEffect, useState } from 'react';
import { Header } from './components/Header';
import MainAppPage from './pages/MainAppPage';
import AboutPage from './pages/AboutPage';
import ContactPage from './pages/ContactPage';
import RegistrationPage from './pages/RegistrationPage';
import LoginPage from './pages/LoginPage';
import ConfirmPage from './pages/ConfirmPage';
import PortfolioPage from './portfolio/PortfolioPage';
import { locales, type Language } from './i18n/locales';
import { legacyPath, memberDestination, pageAt, pagePaths, reportAt, type Page } from './routes';
import { SESSION_EXPIRED_EVENT } from './services/api';
import {
  AUTH_STORAGE_KEY,
  loadStoredSession,
  storeSession,
  type SignInTokens,
} from './services/authService';

export type { Page } from './routes';

function readLocation() {
  return {
    path: legacyPath(window.location.hash) ?? window.location.pathname,
    returnTo: new URLSearchParams(window.location.search).get('returnTo'),
    email: window.history.state?.confirmationEmail as string | undefined,
  };
}

const App: React.FC = () => {
  const [location, setLocation] = useState(readLocation);
  const [language, setLanguage] = useState<Language>('he');
  const [authSession, setAuthSession] = useState(loadStoredSession);
  const { path, returnTo, email } = location;
  const page = pageAt(path);
  const report = reportAt(path);
  const t = locales[language];
  const hebrew = language === 'he';

  const navigate = useCallback((url: string, { replace = false, email }: {
    replace?: boolean;
    email?: string;
  } = {}) => {
    window.history[replace ? 'replaceState' : 'pushState']({ confirmationEmail: email }, '', url);
    setLocation(readLocation());
    window.scrollTo(0, 0);
  }, []);

  useEffect(() => {
    const onHistory = () => {
      const nextPath = legacyPath(window.location.hash);
      if (nextPath) {
        window.history.replaceState(window.history.state, '', nextPath + window.location.search);
      }
      setLocation(readLocation());
    };
    onHistory();
    window.addEventListener('popstate', onHistory);
    window.addEventListener('hashchange', onHistory);
    return () => {
      window.removeEventListener('popstate', onHistory);
      window.removeEventListener('hashchange', onHistory);
    };
  }, []);

  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = hebrew ? 'rtl' : 'ltr';
  }, [language, hebrew]);

  const authUrl = (target: Page, destination = returnTo) =>
    destination ? `${pagePaths[target]}?returnTo=${encodeURIComponent(memberDestination(destination))}` : pagePaths[target];

  const handleNavigate = (target: Page, options?: { email?: string }) => {
    const authPage = target === 'login' || target === 'registration' || target === 'confirm';
    const destination = returnTo ?? (report || page === 'product' ? path : null);
    navigate(authPage ? authUrl(target, destination) : pagePaths[target], { email: options?.email });
  };

  const requireSignIn = () => navigate(authUrl('login', path));

  const endSession = useCallback(() => {
    storeSession(null);
    setAuthSession(null);
  }, []);

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === AUTH_STORAGE_KEY || event.key === null) setAuthSession(loadStoredSession());
    };
    window.addEventListener('storage', onStorage);
    window.addEventListener(SESSION_EXPIRED_EVENT, endSession);
    const timer = authSession
      ? window.setTimeout(endSession, Math.max(0, authSession.expiresAt - Date.now()))
      : undefined;
    return () => {
      window.removeEventListener('storage', onStorage);
      window.removeEventListener(SESSION_EXPIRED_EVENT, endSession);
      window.clearTimeout(timer);
    };
  }, [authSession, endSession]);

  const handleSignIn = (tokens: SignInTokens & { email: string }) => {
    const session = {
      email: tokens.email,
      accessToken: tokens.accessToken,
      expiresAt: Date.now() + (tokens.expiresIn ?? 3600) * 1000,
    };
    storeSession(session);
    setAuthSession(session);
    navigate(memberDestination(returnTo), { replace: true });
  };

  useEffect(() => {
    if (page === 'login' && authSession) navigate(memberDestination(returnTo), { replace: true });
  }, [page, authSession, returnTo, navigate]);

  return (
    <div className="min-h-screen bg-gray-900 text-gray-200">
      <Header
        currentPage={page}
        onNavigate={handleNavigate}
        lang={language}
        setLang={setLanguage}
        t={t.header}
        isAuthenticated={Boolean(authSession)}
        onLogout={endSession}
      />
      {page === 'landing' && (
        <PortfolioPage
          key={path}
          lang={language}
          report={report}
          signedIn={Boolean(authSession)}
          onSignIn={requireSignIn}
          onNavigate={navigate}
        />
      )}
      {page === 'product' && (authSession ? <MainAppPage lang={language} t={t} /> : (
        <main className="mx-auto max-w-2xl px-4 py-16 text-center">
          <h1 className="text-3xl font-bold text-white">{t.main.title}</h1>
          <p className="mt-3 text-gray-300">
            {hebrew ? 'היכנסו כדי לחפש דיווחים בשפה חופשית.' : 'Sign in to search TASE filings in natural language.'}
          </p>
          <button onClick={requireSignIn} className="mt-6 rounded-md bg-cyan-500 px-5 py-2 font-semibold text-gray-950">
            {t.header.login}
          </button>
        </main>
      ))}
      {page === 'pricing' && (
        <main className="mx-auto max-w-2xl px-4 py-16 text-center">
          <h1 className="text-3xl font-bold text-white">{hebrew ? 'גישה לחברי האתר' : 'Member access'}</h1>
          <p className="mt-3 text-gray-300">
            {hebrew
              ? 'חשבון חינם כולל את כל הסיכומים שפורסמו וחיפוש בשפה חופשית.'
              : 'A free account includes all published summaries and natural-language search.'}
          </p>
          {!authSession && (
            <button onClick={() => handleNavigate('registration')} className="mt-6 rounded-md bg-cyan-500 px-5 py-2 font-semibold text-gray-950">
              {t.header.register}
            </button>
          )}
        </main>
      )}
      {page === 'about' && <AboutPage onNavigate={handleNavigate} lang={language} t={t.about} />}
      {page === 'contact' && <ContactPage lang={language} t={t.contact} />}
      {page === 'login' && !authSession && <LoginPage onNavigate={handleNavigate} lang={language} t={t.login} onSignIn={handleSignIn} />}
      {page === 'registration' && <RegistrationPage onNavigate={handleNavigate} lang={language} t={t.registration} />}
      {page === 'confirm' && <ConfirmPage onNavigate={handleNavigate} lang={language} t={t.confirmation} email={email ?? null} />}
      {!page && (
        <main className="mx-auto max-w-2xl px-4 py-16 text-center">
          <h1 className="text-3xl font-bold text-white">{hebrew ? 'העמוד לא נמצא' : 'Page unavailable'}</h1>
          <a href="/" className="mt-4 inline-block text-cyan-400">{hebrew ? 'לכל הדיווחים' : 'Browse reports'}</a>
        </main>
      )}
    </div>
  );
};

export default App;
