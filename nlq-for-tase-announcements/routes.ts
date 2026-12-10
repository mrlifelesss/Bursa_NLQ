export const pagePaths = {
  landing: '/',
  product: '/search',
  pricing: '/pricing',
  about: '/about',
  contact: '/contact',
  registration: '/register',
  login: '/login',
  confirm: '/confirm',
} as const;

export type Page = keyof typeof pagePaths;

const reportPathPattern = /^\/reports\/([A-Za-z0-9][A-Za-z0-9_-]{0,127})\/([A-Za-z0-9][A-Za-z0-9_-]{0,127})$/;

export function reportAt(path: string) {
  const match = reportPathPattern.exec(path);
  return match ? { formSlug: match[1], pageId: match[2] } : undefined;
}

export function pageAt(path: string): Page | undefined {
  if (path === '/reports' || reportAt(path)) return 'landing';
  return (Object.keys(pagePaths) as Page[]).find((page) => pagePaths[page] === path);
}

export function legacyPath(hash: string) {
  const path = hash.slice(1);
  return [pagePaths.landing, '/reports', pagePaths.about].includes(path) || reportAt(path)
    ? path
    : undefined;
}

export function memberDestination(path: string | null) {
  return path && (path === pagePaths.product || reportAt(path)) ? path : pagePaths.product;
}
