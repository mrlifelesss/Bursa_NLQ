import React, { useState } from 'react';
import type { Page } from '../App';
import type { Language, Translation } from '../i18n/locales';
import { signInWithCognito, type SignInTokens } from '../services/authService';

interface LoginPageProps {
  onNavigate: (page: Page, options?: { email?: string }) => void;
  lang: Language;
  t: Translation['login'];
  onSignIn?: (session: SignInTokens & { email: string }) => void;
}

const LoginPage: React.FC<LoginPageProps> = ({ onNavigate, lang, t, onSignIn }) => {
  const [formData, setFormData] = useState({
    email: '',
    password: '',
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    setFormData(prev => ({ ...prev, [name]: value }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    setSubmitting(true);
    setError(null);
    setNeedsConfirmation(false);

    const email = formData.email.trim();

    try {
      const session = await signInWithCognito({
        email,
        password: formData.password,
      });

      if (onSignIn) {
        onSignIn({ ...session, email });
      } else {
        onNavigate('product');
      }
    } catch (err) {
      console.error('Sign-in failed', err);
      let message = t.errorGeneric;
      if (err instanceof Error) {
        if (err.name === 'UserNotConfirmedException') {
          message = t.errorUnconfirmed;
          setNeedsConfirmation(true);
        } else if (err.name === 'NotAuthorizedException' || err.name === 'UserNotFoundException') {
          message = t.errorInvalidCredentials;
        } else {
          message = err.message || t.errorGeneric;
        }
      }
      setError(message);
    } finally {
      setSubmitting(false);
    }
  };

  const [needsConfirmation, setNeedsConfirmation] = useState(false);
  const textAlign = lang === 'he' ? 'text-right' : 'text-left';

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-900 px-4 sm:px-6 lg:px-8 -mt-16">
      <div className="max-w-md w-full space-y-8 bg-gray-800/50 p-10 rounded-xl border border-gray-700">
        <div>
          <h2 className="mt-6 text-center text-3xl font-extrabold text-white">
            {t.title}
          </h2>
        </div>
        
        {error && (
          <div className="rounded-md border border-red-500 bg-red-500/10 px-4 py-3 text-sm text-red-200">
            {error}
            {needsConfirmation && (
              <button type="button" className="mt-2 block underline" onClick={() => onNavigate('confirm', { email: formData.email.trim() })}>
                {lang === 'he' ? 'המשך לאימות החשבון' : 'Continue to account confirmation'}
              </button>
            )}
          </div>
        )}

        <form className="mt-8 space-y-6" onSubmit={handleSubmit}>
          <div className="rounded-md shadow-sm -space-y-px">
            <div>
              <label htmlFor="email" className={`block text-sm font-medium text-gray-300 mb-2 ${textAlign}`}>{t.emailLabel}</label>
              <input
                id="email"
                name="email"
                type="email"
                autoComplete="email"
                required
                value={formData.email}
                onChange={handleInputChange}
                className={`w-full bg-gray-900 border border-gray-600 rounded-md py-2 px-3 text-gray-200 focus:ring-cyan-500 focus:border-cyan-500 ${textAlign}`}
                placeholder={t.emailPlaceholder}
              />
            </div>
            <div className="pt-4">
              <label htmlFor="password" className={`block text-sm font-medium text-gray-300 mb-2 ${textAlign}`}>{t.passwordLabel}</label>
              <input
                id="password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
                value={formData.password}
                onChange={handleInputChange}
                className={`w-full bg-gray-900 border border-gray-600 rounded-md py-2 px-3 text-gray-200 focus:ring-cyan-500 focus:border-cyan-500 ${textAlign}`}
                placeholder={t.passwordPlaceholder}
              />
            </div>
          </div>

          <div>
            <button
              type="submit"
              disabled={submitting}
              className={`group relative w-full flex justify-center py-3 px-4 border border-transparent text-sm font-bold rounded-md text-white bg-cyan-500 hover:bg-cyan-600 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-cyan-500 transition-colors ${submitting ? 'opacity-60 cursor-not-allowed' : ''}`}
            >
              {submitting ? t.submittingLabel : t.loginButton}
            </button>
          </div>
        </form>
        
        <div className="text-center text-sm text-gray-400">
          {t.noAccount}{' '}
          <button onClick={() => onNavigate('registration')} className="font-medium text-cyan-400 hover:text-cyan-300">
            {t.signUp}
          </button>
        </div>
      </div>
    </div>
  );
};

export default LoginPage;
