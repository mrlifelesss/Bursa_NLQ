import React from 'react';
import type { DataItem } from '../types';
import { ExternalLinkIcon, CompanyInfoIcon, StockGraphIcon, StarIcon } from './Icons';
import type { Language, Translation } from '../i18n/locales';

interface DataTableRowProps {
  item: DataItem;
  onSearch: (query: string) => void;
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
  try {
    const date = new Date(dateString);
    const userTimezoneOffset = date.getTimezoneOffset() * 60000;
    const adjustedDate = new Date(date.getTime() + userTimezoneOffset);
    // Use en-GB for DD/MM/YYYY format to be consistent with he-IL
    const locale = lang === 'he' ? 'he-IL' : 'en-GB';
    return adjustedDate.toLocaleDateString(locale, {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
    });
  } catch (e) {
    return dateString;
  }
};

export const DataTableRow: React.FC<DataTableRowProps> = ({ item, onSearch, lang, t, onSummaryClick, onWatchlistClick, isWatched }) => {
  
  const handleCompanyClick = () => {
    if (onSummaryClick) {
      onSummaryClick();
    } else {
      onSearch(`הצג את כל ההודעות של ${item.companyName}`);
    }
  };

  const filingLink = externalLink(item.docLink);
  const companyLink = externalLink(item.companyInfoLink);
  const stockLink = externalLink(item.stockGraphLink);
  const textAlign = lang === 'he' ? 'text-right' : 'text-left';

  return (
      <tr className="hover:bg-gray-700/50 transition-colors duration-150 group">
        <td className="px-4 py-3 align-top">
          <div className="flex items-center gap-2">
             <button 
                onClick={handleCompanyClick}
                className={`text-base text-white hover:text-cyan-400 transition-colors duration-150 truncate ${textAlign}`}
                title={t.landing.companyAnnouncements(item.companyName)}
              >
                {item.companyName}
              </button>
              {onWatchlistClick && (
                <button
                  onClick={onWatchlistClick}
                  title={isWatched ? t.landing.removeFromWatchlist : t.landing.addToWatchlist}
                  className={`${isWatched ? 'text-yellow-400 hover:text-yellow-500' : 'text-gray-500 hover:text-yellow-400'} transition-colors`}
                >
                  <StarIcon className="h-5 w-5" fill={isWatched ? 'currentColor' : 'none'} />
                </button>
              )}
          </div>
          <p className="text-sm text-gray-400">{item.announcementType}</p>
        </td>
        <td className="px-4 py-3 align-top">
          {onSummaryClick ? (
            <button
              onClick={onSummaryClick}
              title={t.landing.announcementSummary}
              className={`text-sm text-gray-300 line-clamp-2 hover:text-gray-100 w-full h-full ${textAlign}`}
            >
              {item.summary}
            </button>
          ) : (
            <p className="text-sm text-gray-300">{item.summary}</p>
          )}
        </td>
        <td className="px-4 py-3 align-top">
          <div className={`flex flex-col ${lang === 'he' ? 'items-start' : 'items-end'}`}>
              <div className={`flex items-center space-x-3 mb-1 ${lang === 'he' ? 'space-x-reverse' : ''}`}>
                {companyLink && (
                  <a href={companyLink} target="_blank" rel="noopener noreferrer" aria-label={t.dataTable.companyInfo} className="text-gray-400 hover:text-cyan-400">
                    <CompanyInfoIcon className="h-5 w-5" />
                  </a>
                )}
                {stockLink && (
                  <a href={stockLink} target="_blank" rel="noopener noreferrer" aria-label={t.dataTable.stockGraph} className="text-gray-400 hover:text-cyan-400">
                    <StockGraphIcon className="h-5 w-5" />
                  </a>
                )}
              </div>
              {item.portfolioUrl && (
                <a href={item.portfolioUrl} className="mb-1 text-sm font-semibold text-cyan-300 hover:underline">
                  {lang === 'he' ? 'לקריאת הסיכום' : 'Read summary'}
                </a>
              )}
              {filingLink && (
                <a
                  href={filingLink}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-1 inline-flex items-center gap-2 text-sm text-cyan-400 hover:text-cyan-200 transition-colors"
                >
                  <span>{t.dataTable.openAnnouncement}</span>
                  <ExternalLinkIcon className="h-4 w-4" />
                </a>
              )}
              <div className="text-xs font-mono text-gray-400">{formatDate(item.announcementDate, lang)}</div>
          </div>
        </td>
      </tr>
  );
};
