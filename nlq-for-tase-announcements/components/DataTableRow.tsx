import React from 'react';
import type { DataItem } from '../types';
import { ExternalLinkIcon, CompanyInfoIcon, StockGraphIcon, StarIcon } from './Icons';
import type { Language, Translation } from '../i18n/locales';

interface DataTableRowProps {
  item: DataItem;
  onSearch: (query: string) => void;
  onOpenReport?: (path: string) => void;
  stacked?: boolean;
  lang: Language;
  t: Translation;
  onSummaryClick?: () => void;
  onWatchlistClick?: () => void;
  isWatched?: boolean;
}

function externalLink(value: string) {
  if (/^https?:\/\//i.test(value)) return value;
  return undefined;
}

const formatDate = (dateString: string, lang: Language) => {
  const date = new Date(dateString);
  if (Number.isNaN(date.getTime())) return dateString;
  return date.toLocaleDateString(lang === 'he' ? 'he-IL' : 'en-GB', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    timeZone: 'UTC',
  });
};

export const DataTableRow: React.FC<DataTableRowProps> = ({ item, onSearch, onOpenReport, stacked, lang, t, onSummaryClick, onWatchlistClick, isWatched }) => {
  
  const handleCompanyClick = () => {
    if (onSummaryClick) {
      onSummaryClick();
    } else {
      onSearch(lang === 'he' ? `הצג את כל ההודעות של ${item.companyName}` : `Show all filings from ${item.companyName}`);
    }
  };

  const filingLink = externalLink(item.docLink);
  const companyLink = externalLink(item.companyInfoLink);
  const stockLink = externalLink(item.stockGraphLink);
  const textAlign = lang === 'he' ? 'text-right' : 'text-left';
  const cell = `px-4 align-top ${stacked ? 'block py-2 md:table-cell md:py-3' : 'py-3'}`;
  const date = formatDate(item.announcementDate, lang);

  return (
      <tr role="row" className={`hover:bg-gray-700/50 transition-colors duration-150 group ${stacked ? 'block py-2 md:table-row md:py-0' : ''}`}>
        <td role="cell" className={cell}>
          <div className="flex items-center gap-2">
             <button 
                onClick={handleCompanyClick}
                className={`min-w-0 break-words text-base text-white hover:text-cyan-400 transition-colors duration-150 ${textAlign}`}
                title={t.landing.companyAnnouncements(item.companyName)}
              >
                <bdi>{item.companyName}</bdi>
              </button>
              {onWatchlistClick && (
                <button
                  onClick={onWatchlistClick}
                  title={isWatched ? t.landing.removeFromWatchlist : t.landing.addToWatchlist}
                  aria-pressed={Boolean(isWatched)}
                  className={`inline-flex h-9 w-9 shrink-0 items-center justify-center ${isWatched ? 'text-yellow-400 hover:text-yellow-500' : 'text-gray-400 hover:text-yellow-400'} transition-colors`}
                >
                  <StarIcon className="h-5 w-5" fill={isWatched ? 'currentColor' : 'none'} />
                </button>
              )}
          </div>
          <p className="break-words text-sm text-gray-300"><bdi>{item.announcementType}</bdi></p>
        </td>
        <td role="cell" className={cell}>
          {onSummaryClick ? (
            <button
              onClick={onSummaryClick}
              title={t.landing.announcementSummary}
              className={`text-sm text-gray-300 line-clamp-2 hover:text-gray-100 w-full h-full ${textAlign}`}
            >
              {item.summary}
            </button>
          ) : (
            <p className="break-words text-base font-semibold text-white" dir="auto">{item.summary}</p>
          )}
        </td>
        <td role="cell" className={cell}>
          <div className={stacked ? 'flex flex-wrap items-center gap-x-4 gap-y-2 md:flex-col md:items-start md:gap-1' : 'flex flex-col items-start'}>
              {item.portfolioUrl && (
                <a href={item.portfolioUrl} onClick={(event) => {
                  if (onOpenReport && item.portfolioUrl && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
                    event.preventDefault();
                    onOpenReport(item.portfolioUrl);
                  }
                }} className="inline-flex min-h-9 items-center text-sm font-semibold text-cyan-300 underline underline-offset-4">
                  {lang === 'he' ? 'לקריאת הסיכום' : 'Read summary'}
                </a>
              )}
              {filingLink && (
                <a href={filingLink} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-9 items-center gap-2 text-sm text-cyan-300 hover:text-cyan-100">
                  <span>{t.dataTable.openAnnouncement}</span>
                  <ExternalLinkIcon className="h-4 w-4 shrink-0" aria-hidden="true" />
                </a>
              )}
              {(companyLink || stockLink) && <div className="flex items-center gap-1">
                {companyLink && (
                  <a href={companyLink} target="_blank" rel="noopener noreferrer" aria-label={t.dataTable.companyInfo} className="inline-flex h-9 w-9 items-center justify-center text-gray-300 hover:text-cyan-300">
                    <CompanyInfoIcon className="h-5 w-5" />
                  </a>
                )}
                {stockLink && (
                  <a href={stockLink} target="_blank" rel="noopener noreferrer" aria-label={t.dataTable.stockGraph} className="inline-flex h-9 w-9 items-center justify-center text-gray-300 hover:text-cyan-300">
                    <StockGraphIcon className="h-5 w-5" />
                  </a>
                )}
              </div>}
              {date && <time dateTime={item.announcementDate} dir="ltr" className="text-xs font-mono text-gray-300">{date}</time>}
          </div>
        </td>
      </tr>
  );
};
