import { useId, useState, type InputHTMLAttributes } from 'react';
import type { Language } from '../i18n/locales';

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'lang'> & {
  lang: Language;
  label: string;
};

export function PasswordField({ lang, label, id, className, ...props }: Props) {
  const fallbackId = useId();
  const inputId = id ?? fallbackId;
  const [visible, setVisible] = useState(false);
  const show = lang === 'he' ? 'הצגה' : 'Show';
  const hide = lang === 'he' ? 'הסתרה' : 'Hide';
  return (
    <div>
      <label htmlFor={inputId} className="mb-2 block text-sm font-medium text-gray-300">{label}</label>
      <div className="flex gap-2">
        <input
          {...props}
          id={inputId}
          type={visible ? 'text' : 'password'}
          dir="ltr"
          spellCheck={false}
          autoCapitalize="none"
          className={`min-h-10 min-w-0 flex-1 rounded-md border border-gray-600 bg-gray-900 px-3 py-2 text-gray-100 ${className ?? ''}`}
        />
        <button
          type="button"
          aria-controls={inputId}
          aria-label={visible ? (lang === 'he' ? 'הסתרת סיסמה' : 'Hide password') : (lang === 'he' ? 'הצגת סיסמה' : 'Show password')}
          onClick={() => setVisible(!visible)}
          className="shrink-0 rounded-md border border-gray-600 px-3 text-sm font-semibold text-gray-200 hover:bg-gray-700"
        >
          {visible ? hide : show}
        </button>
      </div>
    </div>
  );
}
