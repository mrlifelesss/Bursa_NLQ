import { loadStoredSession, storeSession } from './authService';

const API_BASE = (import.meta.env.VITE_BACKEND_BASE ?? '').replace(/\/+$/, '');

export const SESSION_EXPIRED_EVENT = 'bursa-session-expired';

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
    this.name = 'ApiError';
  }
}

function notifySessionExpired() {
  storeSession(null);
  window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
}

export async function apiFetch(
  path: string,
  init: RequestInit = {},
  { member = false }: { member?: boolean } = {},
): Promise<Response> {
  if (!path.startsWith('/') || path.startsWith('//') || /[\\\u0000-\u001f]/.test(path)) {
    throw new Error('API requests require an application path');
  }

  const headers = new Headers(init.headers);
  const session = member ? loadStoredSession() : null;
  if (member && !session) {
    notifySessionExpired();
    throw new ApiError(401, 'Sign-in required');
  }
  if (session) {
    headers.set('Authorization', `Bearer ${session.accessToken}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    ...(member ? { cache: 'no-store', redirect: 'error' } : {}),
  });
  if (response.ok) return response;

  // A request from an older session must not sign out a newly signed-in user.
  if (session && response.status === 401) {
    const currentSession = loadStoredSession();
    if (!currentSession || currentSession.accessToken === session.accessToken) {
      notifySessionExpired();
    }
  }

  const body = await response.json().catch(() => null);
  const message = typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status})`;
  throw new ApiError(response.status, message);
}
