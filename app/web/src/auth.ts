import { UserManager, WebStorageStateStore } from 'oidc-client-ts';
import type { AppConfig } from './config';

let um: UserManager | null = null;
let domain = '';
let clientId = '';

/** Cognito managed login with PKCE. The app never sees a password or an MFA code. */
export function initAuth(c: AppConfig) {
  domain = c.domain;
  clientId = c.clientId;
  um = new UserManager({
    authority: c.authority, client_id: c.clientId,
    redirect_uri: `${location.origin}/auth/callback`, post_logout_redirect_uri: `${location.origin}/`,
    response_type: 'code', scope: 'openid email profile', automaticSilentRenew: false,
    userStore: new WebStorageStateStore({ store: window.sessionStorage }),
  });
}

export interface Me { email: string; groups: string[]; token: string }

export async function currentUser(): Promise<Me | null> {
  if (!um) return null;
  const u = await um!.getUser();
  if (!u || u.expired) return null;
  const g = u.profile['cognito:groups'];
  return { email: String(u.profile.email ?? ''), groups: Array.isArray(g) ? g.map(String) : [], token: u.id_token ?? '' };
}
export const signIn = (returnTo = location.pathname) => {
  if (!um) throw new Error('Sign-in is not configured on this site.');
  return um.signinRedirect({ state: { returnTo } });
};
export async function handleCallback(): Promise<string> {
  const u = await um!.signinRedirectCallback();
  const s = u.state as { returnTo?: string } | undefined;
  return s?.returnTo && s.returnTo.startsWith('/') && !s.returnTo.startsWith('/auth') ? s.returnTo : '/';
}
export async function signOut() {
  await um!.removeUser();
  location.href = `https://${domain}/logout?client_id=${encodeURIComponent(clientId)}&logout_uri=${encodeURIComponent(`${location.origin}/`)}`;
}
