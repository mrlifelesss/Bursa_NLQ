import type {
  AnnouncementsResponse,
  CompanyCandidateGroup,
  DataItem,
  Diagnostics,
  FilterConfig,
} from '../types';
import { apiFetch } from './api';
import { reportAt } from '../routes';

const isNonEmptyString = (value: unknown): value is string =>
  typeof value === 'string' && value.trim().length > 0;

const isPlainRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === 'object' && !Array.isArray(value);

const normalizeFilterConfig = (raw: unknown): FilterConfig => {
  const source = isPlainRecord(raw) ? raw : {};
  const filters: FilterConfig = {};
  if (Array.isArray(source.companyNames)) {
    const names = source.companyNames.filter(isNonEmptyString);
    if (names.length) {
      filters.companyNames = names;
    }
  }
  if (Array.isArray(source.announcementTypes)) {
    const types = source.announcementTypes.filter(isNonEmptyString);
    if (types.length) {
      filters.announcementTypes = types;
    }
  }
  if (isNonEmptyString(source.startDate)) {
    filters.startDate = source.startDate;
  }
  if (isNonEmptyString(source.endDate)) {
    filters.endDate = source.endDate;
  }
  return filters;
};

const normalizeDiagnostics = (raw: unknown): Diagnostics => {
  const source = isPlainRecord(raw) ? raw : {};
  const notes = Array.isArray(source.notes)
    ? source.notes.map((note) => String(note))
    : [];

  const mapIfRecord = (value: unknown) =>
    isPlainRecord(value)
      ? Object.fromEntries(
          Object.entries(value).map(([key, val]) => [key, String(val)])
        )
      : undefined;

  const companyCandidates: CompanyCandidateGroup[] | undefined = Array.isArray(
    source.companyCandidates
  )
    ? source.companyCandidates
        .filter(isPlainRecord)
        .map((group) => ({
          alias: isNonEmptyString(group.alias) ? group.alias : '',
          candidates: Array.isArray(group.candidates)
            ? group.candidates.filter(isNonEmptyString)
            : [],
        }))
        .filter((group) => group.alias && group.candidates.length > 1)
    : undefined;

  const diagnostics: Diagnostics = {
    confidence: typeof source.confidence === 'number' ? source.confidence : 0,
    notes,
    error: isNonEmptyString(source.error) ? source.error : null,
    matchedCompanyAliases: mapIfRecord(source.matchedCompanyAliases),
    matchedReportAliases: mapIfRecord(source.matchedReportAliases),
    heuristicsText: isNonEmptyString(source.heuristicsText)
      ? source.heuristicsText
      : null,
    finalText: isNonEmptyString(source.finalText) ? source.finalText : null,
    companyCandidates,
  };

  return diagnostics;
};

const normalizeDataItems = (raw: unknown): DataItem[] => {
  if (!Array.isArray(raw)) {
    return [];
  }

  const toStringOrEmpty = (value: unknown) =>
    isNonEmptyString(value) ? value : value == null ? '' : String(value);

  return raw
    .map((entry, index): DataItem | null => {
      if (!isPlainRecord(entry)) {
        return null;
      }
      const record = entry as Record<string, unknown>;
      const idValue = record.id;
      const id =
        typeof idValue === 'number'
          ? idValue
          : Number.parseInt(String(idValue ?? index + 1), 10) || index + 1;

      const companyName = toStringOrEmpty(
        record.companyName ?? record.issuerName ?? record.company_name_he ?? record.company_name_en
      );

      const announcementType = toStringOrEmpty(record.announcementType ?? record.form_type);
      const announcementDate = toStringOrEmpty(record.announcementDate ?? record.publicationDate);
      const summary = toStringOrEmpty(record.summary ?? record.title ?? record.subject);
      const docLink = toStringOrEmpty(record.docLink ?? record.url) || '#';
      const companyInfoLink =
        toStringOrEmpty(record.companyInfoLink ?? '#') || '#';
      const stockGraphLink =
        toStringOrEmpty(record.stockGraphLink ?? '#') || '#';
      const proSummaryLink =
        toStringOrEmpty(record.proSummaryLink ?? record.pro_url ?? record.proUrl) || docLink || '#';

      return {
        id,
        reportId: isNonEmptyString(record.reportId) ? record.reportId : null,
        portfolioUrl: typeof record.portfolioUrl === 'string' && reportAt(record.portfolioUrl)
          ? record.portfolioUrl
          : null,
        companyName,
        announcementType,
        announcementDate,
        summary,
        docLink,
        webLink: docLink,
        companyInfoLink,
        stockGraphLink,
        proSummaryLink,
      } satisfies DataItem;
    })
    .filter((item): item is DataItem => Boolean(item));
};

export const fetchAnnouncements = async (
  query: string,
  overrides: { companies_override?: string[] } = {},
  signal?: AbortSignal,
): Promise<AnnouncementsResponse> => {
  const response = await apiFetch('/announcements', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({ query, ...overrides }),
  }, { member: true });

  const data: unknown = await response.json();
  if (!isPlainRecord(data) || !Array.isArray(data.items)) {
    throw new Error('Invalid search response');
  }

  const items = normalizeDataItems(data.items);
  return {
    items,
    fetched: typeof data.fetched === 'number' ? data.fetched : items.length,
    filters: normalizeFilterConfig(data.filters),
    diagnostics: normalizeDiagnostics(data.diagnostics),
    renderedPartiql: null,
  };
};
