import { useState, useRef, useCallback, useEffect } from 'react';
import { apiFetch } from '../services/api';

export const useAutocomplete = () => {
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const controllerRef = useRef<AbortController | null>(null);

  const getSuggestions = useCallback(async (currentWord: string) => {
    const trimmed = currentWord.trim();

    if (!trimmed) {
      controllerRef.current?.abort();
      setSuggestions([]);
      return;
    }

    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;

    try {
      const response = await apiFetch(
        `/smart-suggestions?q=${encodeURIComponent(trimmed)}&limit=8`,
        { signal: controller.signal },
        { member: true },
      );

      const payload = await response.json();
      const list: unknown[] = Array.isArray(payload?.suggestions) ? payload.suggestions : [];
      const remote = list
        .map((item: unknown) => {
          if (typeof item === 'string') {
            return item;
          }
          if (item && typeof item === 'object') {
            const record = item as Record<string, unknown>;
            if (typeof record.alias === 'string' && record.alias.trim()) {
              return record.alias;
            }
            if (typeof record.canonical === 'string' && record.canonical.trim()) {
              return record.canonical;
            }
          }
          return null;
        })
        .filter((value): value is string => isNonEmptyString(value));

      if (!controller.signal.aborted) setSuggestions(Array.from(new Set(remote)).slice(0, 8));
    } catch {
      if (!controller.signal.aborted) setSuggestions([]);
    }
  }, []);

  useEffect(() => () => controllerRef.current?.abort(), []);

  return { suggestions, getSuggestions };
};

function isNonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}
