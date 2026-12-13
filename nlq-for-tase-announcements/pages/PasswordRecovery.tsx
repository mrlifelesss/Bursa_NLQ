import { useEffect, useRef, useState, type FormEvent } from 'react';
import { PasswordField } from '../components/PasswordField';
import type { Language } from '../i18n/locales';
import { requestPasswordReset, resetPassword } from '../services/authService';

const copy = {
  en: {
    title: 'Reset your password',
    instructions: 'Enter the email address you use to sign in.',
    sent: 'If account recovery is available, you’ll receive a verification code.',
    email: 'Email address',
    code: 'Verification code',
    password: 'New password',
    send: 'Send code',
    resend: 'Send another code',
    reset: 'Set new password',
    waiting: 'Please wait…',
    back: 'Back to sign in',
    changeEmail: 'Use a different email address',
    requestError: 'We couldn’t request a verification code. Try again in a few minutes.',
    resetError: 'We couldn’t reset your password. Check the code or request a new one.',
    passwordError: 'Choose a stronger password that meets your account’s password requirements.',
  },
  he: {
    title: 'איפוס סיסמה',
    instructions: 'הזינו את כתובת הדוא״ל שאיתה אתם נכנסים לחשבון.',
    sent: 'אם ניתן לשחזר את החשבון, יישלח אליכם קוד אימות.',
    email: 'כתובת דוא״ל',
    code: 'קוד אימות',
    password: 'סיסמה חדשה',
    send: 'שליחת קוד',
    resend: 'שליחת קוד נוסף',
    reset: 'שמירת הסיסמה החדשה',
    waiting: 'אנא המתינו…',
    back: 'חזרה לכניסה',
    changeEmail: 'שימוש בכתובת דוא״ל אחרת',
    requestError: 'לא ניתן היה לבקש קוד אימות. נסו שוב בעוד כמה דקות.',
    resetError: 'לא ניתן היה לאפס את הסיסמה. בדקו את הקוד או בקשו קוד חדש.',
    passwordError: 'בחרו סיסמה חזקה יותר שעומדת בדרישות החשבון.',
  },
};

const inputClass = 'mt-2 min-h-10 w-full rounded-md border border-gray-600 bg-gray-900 px-3 py-2 text-gray-100';
const buttonClass = 'min-h-11 w-full rounded-md bg-cyan-400 px-3 py-2 font-bold text-gray-950 hover:bg-cyan-300 disabled:opacity-60';

export function PasswordRecovery({ lang, initialEmail, onBack, onReset }: {
  lang: Language;
  initialEmail: string;
  onBack: () => void;
  onReset: (email: string) => void;
}) {
  const t = copy[lang];
  const [email, setEmail] = useState(initialEmail);
  const [sent, setSent] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string>();
  const codeRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (sent) codeRef.current?.focus();
  }, [sent]);

  async function sendCode() {
    if (pending) return;
    setPending(true);
    setError(undefined);
    try {
      await requestPasswordReset(email.trim());
      setSent(true);
    } catch (err) {
      // Keep the same next step when the address has no recoverable account.
      if (err instanceof Error && ['UserNotFoundException', 'InvalidParameterException', 'NotAuthorizedException'].includes(err.name)) {
        setSent(true);
      } else {
        setError(t.requestError);
      }
    } finally {
      setPending(false);
    }
  }

  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const data = new FormData(event.currentTarget);
    setPending(true);
    setError(undefined);
    try {
      await resetPassword(email.trim(), String(data.get('code')).trim(), String(data.get('password')));
      onReset(email.trim());
    } catch (err) {
      setError(err instanceof Error && err.name === 'InvalidPasswordException' ? t.passwordError : t.resetError);
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <h1 tabIndex={-1} className="text-2xl font-bold text-white sm:text-3xl">{t.title}</h1>
      <p className="mt-3 text-gray-300" role="status">{sent ? t.sent : t.instructions}</p>
      {error && <p role="alert" className="mt-4 rounded-md bg-red-900/30 p-3 text-red-200">{error}</p>}
      {sent ? (
        <>
          <form className="mt-5 space-y-4" onSubmit={confirm}>
            <label className="block text-sm font-medium text-gray-300">
              {t.code}
              <input ref={codeRef} name="code" className={inputClass} dir="ltr" inputMode="numeric" autoComplete="one-time-code" required />
            </label>
            <PasswordField lang={lang} label={t.password} name="password" autoComplete="new-password" required />
            <button type="submit" disabled={pending} className={buttonClass}>{pending ? t.waiting : t.reset}</button>
          </form>
          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-cyan-300">
            <button type="button" className="min-h-9 underline disabled:opacity-60" disabled={pending} onClick={() => void sendCode()}>{t.resend}</button>
            <button type="button" className="min-h-9 underline disabled:opacity-60" disabled={pending} onClick={() => { setSent(false); setError(undefined); }}>{t.changeEmail}</button>
          </div>
        </>
      ) : (
        <form className="mt-5 space-y-4" onSubmit={(event) => { event.preventDefault(); void sendCode(); }}>
          <label className="block text-sm font-medium text-gray-300">
            {t.email}
            <input type="email" autoComplete="email" dir="ltr" className={inputClass} value={email} onChange={(event) => setEmail(event.target.value)} required />
          </label>
          <button type="submit" disabled={pending} className={buttonClass}>{pending ? t.waiting : t.send}</button>
        </form>
      )}
      <button type="button" disabled={pending} onClick={onBack} className="mt-3 min-h-9 text-sm font-semibold text-cyan-300 underline disabled:opacity-60">{t.back}</button>
    </>
  );
}
