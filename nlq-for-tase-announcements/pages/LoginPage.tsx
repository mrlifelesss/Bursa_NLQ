import { useEffect, useRef, useState, type FormEvent } from 'react';
import type { Page } from '../routes';
import type { Language, Translation } from '../i18n/locales';
import { PasswordField } from '../components/PasswordField';
import { signInWithCognito, type SignInTokens } from '../services/authService';
import { PasswordRecovery } from './PasswordRecovery';

interface LoginPageProps {
  onNavigate: (page: Page, options?: { email?: string }) => void;
  lang: Language;
  t: Translation['login'];
  onSignIn?: (session: SignInTokens & { email: string }) => void;
}

export default function LoginPage({ onNavigate, lang, t, onSignIn }: LoginPageProps) {
  const [email, setEmail] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string>();
  const [needsConfirmation, setNeedsConfirmation] = useState(false);
  const [recovering, setRecovering] = useState(false);
  const [resetComplete, setResetComplete] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const hebrew = lang === 'he';

  useEffect(() => {
    panelRef.current?.querySelector('h1')?.focus({ preventScroll: true });
  }, [recovering]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    const username = email.trim();
    const password = String(new FormData(event.currentTarget).get('password'));
    setSubmitting(true);
    setError(undefined);
    setResetComplete(false);
    setNeedsConfirmation(false);

    try {
      const session = await signInWithCognito({ email: username, password });
      if (onSignIn) onSignIn({ ...session, email: username });
      else onNavigate('product');
    } catch (err) {
      const name = err instanceof Error ? err.name : '';
      if (name === 'UserNotConfirmedException') {
        setError(t.errorUnconfirmed);
        setNeedsConfirmation(true);
      } else if (name === 'NotAuthorizedException' || name === 'UserNotFoundException') {
        setError(t.errorInvalidCredentials);
      } else {
        setError(t.errorGeneric);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="mx-auto max-w-lg px-4 py-10 sm:py-16">
      <div ref={panelRef} className="rounded-xl border border-gray-700 bg-gray-800/50 p-5 sm:p-8">
        {recovering ? (
          <PasswordRecovery
            lang={lang}
            initialEmail={email}
            onBack={() => setRecovering(false)}
            onReset={(account) => {
              setEmail(account);
              setResetComplete(true);
              setRecovering(false);
            }}
          />
        ) : (
          <>
            <h1 tabIndex={-1} className="text-2xl font-bold text-white sm:text-3xl">{t.title}</h1>
            {resetComplete && (
              <p role="status" className="mt-4 rounded-md bg-cyan-950 p-3 text-cyan-100">
                {hebrew ? 'הסיסמה עודכנה. אפשר להיכנס עם הסיסמה החדשה.' : 'Password updated. Sign in with your new password.'}
              </p>
            )}
            {error && (
              <div role="alert" className="mt-4 rounded-md border border-red-500 bg-red-500/10 px-4 py-3 text-sm text-red-200">
                {error}
                {needsConfirmation && (
                  <button type="button" className="mt-2 block min-h-9 underline" onClick={() => onNavigate('confirm', { email: email.trim() })}>
                    {hebrew ? 'המשך לאימות החשבון' : 'Continue to account confirmation'}
                  </button>
                )}
              </div>
            )}
            <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
              <label className="block text-sm font-medium text-gray-300">
                {t.emailLabel}
                <input
                  name="email"
                  type="email"
                  dir="ltr"
                  autoComplete="username"
                  required
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  className="mt-2 min-h-10 w-full rounded-md border border-gray-600 bg-gray-900 px-3 py-2 text-gray-100"
                />
              </label>
              <PasswordField lang={lang} label={t.passwordLabel} name="password" autoComplete="current-password" required />
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  setError(undefined);
                  setResetComplete(false);
                  setRecovering(true);
                }}
                className="min-h-9 text-sm font-semibold text-cyan-300 underline disabled:opacity-60"
              >
                {t.forgotPassword}
              </button>
              <button type="submit" disabled={submitting} className="block min-h-11 w-full rounded-md bg-cyan-400 px-3 py-2 font-bold text-gray-950 hover:bg-cyan-300 disabled:opacity-60">
                {submitting ? t.submittingLabel : t.loginButton}
              </button>
            </form>
            <p className="mt-4 text-sm text-gray-300">
              {t.noAccount}{' '}
              <button type="button" onClick={() => onNavigate('registration')} className="min-h-9 font-semibold text-cyan-300 underline">
                {t.signUp}
              </button>
            </p>
          </>
        )}
      </div>
    </main>
  );
}
