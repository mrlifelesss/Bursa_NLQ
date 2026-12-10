export interface DataItem {
  id: number;
  reportId?: string | null;
  portfolioUrl?: string | null;
  companyName: string;
  announcementType: string;
  announcementDate: string; // YYYY-MM-DD format
  summary: string;
  docLink: string;
  webLink: string; // Maintained for potential future use, but replaced in UI
  companyInfoLink: string;
  stockGraphLink: string;
  proSummaryLink: string;
}

export interface FilterConfig {
  companyNames?: string[];
  announcementTypes?: string[];
  startDate?: string; // YYYY-MM-DD format
  endDate?: string; // YYYY-MM-DD format
}

export interface CompanyCandidateGroup {
  /** The alias phrase as matched in the query (e.g. "אשטרום") */
  alias: string;
  /** All issuers that phrase can refer to */
  candidates: string[];
}

export interface Diagnostics {
  confidence: number;
  notes: string[];
  error: string | null;
  matchedCompanyAliases?: Record<string, string>;
  matchedReportAliases?: Record<string, string>;
  heuristicsText: string | null;
  finalText: string | null;
  /** Ambiguous company mentions the user may want to disambiguate */
  companyCandidates?: CompanyCandidateGroup[];
}

export interface AnnouncementsResponse {
  items: DataItem[];
  fetched: number;
  filters: FilterConfig;
  diagnostics: Diagnostics;
  renderedPartiql: string | null;
  rawItems?: unknown;
}

export interface TopAnnouncementItem {
  id: number;
  companyName: string;
  date: string;
  officialTitle: string;
  aiTitleSummary: string;
  analysisTag: 'תדריך למשקיע' | 'ניתוח מהיר';
  eventTypeTag: string;
  summaryPreview: { heading: string; text: string }[];
}
