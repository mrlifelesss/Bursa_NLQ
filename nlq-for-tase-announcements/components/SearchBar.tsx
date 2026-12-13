import { useId, useState, type KeyboardEvent, type Ref } from 'react';
import { useAutocomplete } from '../hooks/useAutocomplete';
import type { Language } from '../i18n/locales';
import { SearchIcon } from './Icons';

const copy = {
  en: {
    label: 'Search query',
    submit: 'Search',
    examples: 'Try an example',
    suggestions: 'Search suggestions',
    queries: ['10 latest reports', 'Teva filings in the last 30 days', 'Dividend announcements'],
  },
  he: {
    label: 'מה לחפש?',
    submit: 'חיפוש',
    examples: 'אפשר לנסות אחת מהדוגמאות',
    suggestions: 'הצעות לחיפוש',
    queries: ['10 הדיווחים האחרונים', 'הדיווחים האחרונים של טבע', 'דיווחים על חלוקת דיבידנד'],
  },
};

interface SearchBarProps {
  lang: Language;
  query: string;
  onQueryChange: (query: string) => void;
  onSearch: (query: string) => void;
  inputRef: Ref<HTMLInputElement>;
}

export function SearchBar({ lang, query, onQueryChange, onSearch, inputRef }: SearchBarProps) {
  const t = copy[lang];
  const inputId = useId();
  const listId = useId();
  const { suggestions, getSuggestions } = useAutocomplete();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const expanded = open && suggestions.length > 0;

  function closePopup() {
    setOpen(false);
    setActive(-1);
    void getSuggestions('');
  }

  function accept(suggestion: string) {
    onQueryChange(query.replace(/\S+$/, () => suggestion) + ' ');
    closePopup();
  }

  function submit(text: string) {
    closePopup();
    onSearch(text);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      closePopup();
    } else if (expanded && event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((index) => Math.min(index + 1, suggestions.length - 1));
    } else if (expanded && event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((index) => index < 0 ? suggestions.length - 1 : Math.max(index - 1, 0));
    } else if (expanded && event.key === 'Enter' && suggestions[active]) {
      event.preventDefault();
      accept(suggestions[active]);
    }
  }

  return (
    <div className="w-full max-w-3xl">
      <form role="search" onSubmit={(event) => { event.preventDefault(); submit(query); }}>
        <label htmlFor={inputId} className="mb-2 block font-semibold text-white">{t.label}</label>
        <div className="flex gap-2">
          <div className="relative min-w-0 flex-1">
            <input
              ref={inputRef}
              id={inputId}
              type="text"
              role="combobox"
              dir="auto"
              autoComplete="off"
              aria-autocomplete="list"
              aria-expanded={expanded}
              aria-controls={expanded ? listId : undefined}
              aria-activedescendant={expanded && suggestions[active] ? `${listId}-${active}` : undefined}
              value={query}
              onBlur={closePopup}
              onKeyDown={handleKeyDown}
              onChange={(event) => {
                const next = event.target.value;
                onQueryChange(next);
                setOpen(true);
                setActive(-1);
                void getSuggestions(next.match(/\S+$/)?.[0] ?? '');
              }}
              placeholder={t.queries[0]}
              className="min-h-12 w-full rounded-lg border border-gray-600 bg-gray-800 px-3 py-2.5 text-white placeholder:text-gray-400"
            />
            {expanded && (
              <ul id={listId} role="listbox" aria-label={t.suggestions} className="absolute inset-x-0 z-10 mt-1 max-h-60 overflow-y-auto rounded-lg border border-gray-600 bg-gray-800 shadow-lg">
                {suggestions.map((suggestion, index) => (
                  <li
                    key={suggestion}
                    id={`${listId}-${index}`}
                    role="option"
                    aria-selected={index === active}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => accept(suggestion)}
                    className={`cursor-pointer px-3 py-2.5 hover:bg-gray-700 ${index === active ? 'bg-gray-700' : ''}`}
                  >
                    <bdi>{suggestion}</bdi>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <button type="submit" className="inline-flex shrink-0 items-center gap-2 rounded-lg bg-cyan-400 px-3 font-bold text-gray-950 hover:bg-cyan-300 sm:px-4">
            <SearchIcon className="hidden h-4 w-4 sm:block" aria-hidden="true" />
            {t.submit}
          </button>
        </div>
      </form>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="text-sm text-gray-300">{t.examples}</span>
        {t.queries.map((example) => (
          <button key={example} type="button" onClick={() => submit(example)} className="min-h-9 rounded-full border border-gray-600 px-3 py-1 text-sm text-gray-200 hover:border-cyan-300 hover:text-cyan-200">
            <bdi>{example}</bdi>
          </button>
        ))}
      </div>
    </div>
  );
}
