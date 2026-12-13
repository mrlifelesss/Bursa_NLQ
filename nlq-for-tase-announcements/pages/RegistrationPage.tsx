import React, { useState } from 'react';
import type { Page } from '../routes';
import type { Language, Translation } from '../i18n/locales';
import { PasswordField } from '../components/PasswordField';
import { signUpWithCognito } from '../services/authService';

interface RegistrationPageProps {
  onNavigate: (page: Page, options?: { email?: string }) => void;
  lang: Language;
  t: Translation['registration'];
}

export default function RegistrationPage({ onNavigate, lang, t }: RegistrationPageProps) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string>();
  const hebrew = lang === 'he';
  const fields = [
    { name: 'name', type: 'text', autoComplete: 'name', label: t.nameLabel },
    { name: 'email', type: 'email', autoComplete: 'email', label: t.emailLabel },
  ];

  async function register(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    const data = new FormData(event.currentTarget);
    const email = String(data.get('email')).trim();
    setSubmitting(true);
    setError(undefined);
    try {
      const result = await signUpWithCognito({
        email,
        name: String(data.get('name')).trim(),
        password: String(data.get('password')),
      });
      onNavigate(result.UserConfirmed ? 'login' : 'confirm', { email });
    } catch (err) {
      setError(err instanceof Error ? err.message : hebrew ? 'ההרשמה נכשלה. נסו שוב.' : 'Registration failed. Try again.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="mx-auto max-w-lg px-4 py-12">
      <h1 className="text-3xl font-bold text-white">{t.title}</h1>
      <p className="my-5 text-gray-300">
        {hebrew
          ? 'חשבון חינם פותח את כל הסיכומים וחיפוש דיווחים בשפה חופשית.'
          : 'Create a free account to read full summaries and search filings in natural language.'}
      </p>
      {error && <p role="alert" className="mb-4 rounded border border-red-500 p-3 text-red-200">{error}</p>}
      <form onSubmit={register} className="space-y-5 rounded-lg border border-gray-700 bg-gray-800/50 p-6">
        {fields.map(({ name, type, autoComplete, label }) => (
          <label key={name} className="block text-sm text-gray-300">
            {label}
            <input name={name} type={type} dir={type === 'email' ? 'ltr' : 'auto'} autoComplete={autoComplete} required className="mt-2 w-full rounded border border-gray-600 bg-gray-900 px-3 py-2 text-white" />
          </label>
        ))}
        <PasswordField lang={lang} name="password" label={t.passwordLabel} autoComplete="new-password" required />
        <button disabled={submitting} className="w-full rounded bg-cyan-500 px-4 py-2 font-bold text-gray-950 disabled:opacity-60">
          {submitting ? t.submittingLabel : t.submitButton}
        </button>
      </form>
      <button type="button" onClick={() => onNavigate('login')} className="mt-5 text-sm text-cyan-400 hover:underline">
        {hebrew ? 'כבר יש לכם חשבון? כניסה' : 'Already have an account? Sign in'}
      </button>
    </main>
  );
}
