export interface AuthSession {
  displayName: string;
  machineId: string;
  token?: string;
  idToken?: string;
  provider: 'keycloak' | 'dev';
}

const STORAGE_KEY = 'vd_auth_session';
const PKCE_KEY = 'vd_pkce_verifier';
const PENDING_MACHINE_KEY = 'vd_pending_machine';

const KC_URL = (import.meta.env.VITE_KEYCLOAK_URL || '').replace(/\/$/, '');
const KC_REALM = import.meta.env.VITE_KEYCLOAK_REALM || '';
const KC_CLIENT_ID = import.meta.env.VITE_KEYCLOAK_CLIENT_ID || '';

export const isKeycloakConfigured = Boolean(KC_URL && KC_REALM && KC_CLIENT_ID);

function base64Url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

function parseJwtPayload(jwt: string): Record<string, unknown> {
  const payload = jwt.split('.')[1] || '';
  const padded = payload.replace(/-/g, '+').replace(/_/g, '/');
  return JSON.parse(
    decodeURIComponent(
      atob(padded)
        .split('')
        .map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
        .join('')
    )
  );
}

export function getStoredSession(): AuthSession | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSession;
    return parsed.machineId && parsed.displayName ? parsed : null;
  } catch {
    return null;
  }
}

export function loginDev(name: string, machineId: string): AuthSession {
  const session: AuthSession = {
    displayName: name.trim(),
    machineId,
    provider: 'dev',
  };
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  return session;
}

export async function startKeycloakLogin(machineId: string): Promise<void> {
  const random = crypto.getRandomValues(new Uint8Array(32));
  const verifier = base64Url(random);
  sessionStorage.setItem(PKCE_KEY, verifier);
  sessionStorage.setItem(PENDING_MACHINE_KEY, machineId);

  const digest = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(verifier)
  );
  const challenge = base64Url(new Uint8Array(digest));
  const redirectUri = window.location.origin + window.location.pathname;

  const params = new URLSearchParams({
    client_id: KC_CLIENT_ID,
    redirect_uri: redirectUri,
    response_type: 'code',
    scope: 'openid profile email',
    code_challenge: challenge,
    code_challenge_method: 'S256',
  });

  window.location.assign(
    `${KC_URL}/realms/${KC_REALM}/protocol/openid-connect/auth?${params}`
  );
}

export async function completeKeycloakCallback(
  fallbackMachineId: string
): Promise<AuthSession | null> {
  if (!isKeycloakConfigured) return null;
  const url = new URL(window.location.href);
  const code = url.searchParams.get('code');
  const verifier = sessionStorage.getItem(PKCE_KEY);
  if (!code || !verifier) return null;

  const pendingMachine =
    sessionStorage.getItem(PENDING_MACHINE_KEY) || fallbackMachineId;
  sessionStorage.removeItem(PKCE_KEY);
  sessionStorage.removeItem(PENDING_MACHINE_KEY);

  const redirectUri = window.location.origin + window.location.pathname;
  const res = await fetch(
    `${KC_URL}/realms/${KC_REALM}/protocol/openid-connect/token`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        grant_type: 'authorization_code',
        client_id: KC_CLIENT_ID,
        code,
        redirect_uri: redirectUri,
        code_verifier: verifier,
      }),
    }
  );

  window.history.replaceState({}, document.title, redirectUri);
  if (!res.ok) throw new Error(`Keycloak inloggen mislukt (${res.status})`);

  const tokens = await res.json();
  const claims = parseJwtPayload(tokens.id_token || tokens.access_token);
  const displayName = String(
    claims.name || claims.preferred_username || claims.email || 'Gebruiker'
  );
  const machineId = String(claims.machine_id || pendingMachine);

  const session: AuthSession = {
    displayName,
    machineId,
    token: tokens.access_token,
    idToken: tokens.id_token,
    provider: 'keycloak',
  };
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
  return session;
}

export function logoutSession(): void {
  const current = getStoredSession();
  sessionStorage.removeItem(STORAGE_KEY);

  if (current?.provider === 'keycloak' && isKeycloakConfigured) {
    const redirectUri = window.location.origin + window.location.pathname;
    const params = new URLSearchParams({
      client_id: KC_CLIENT_ID,
      post_logout_redirect_uri: redirectUri,
    });
    if (current.idToken) params.set('id_token_hint', current.idToken);
    window.location.assign(
      `${KC_URL}/realms/${KC_REALM}/protocol/openid-connect/logout?${params}`
    );
  }
}
