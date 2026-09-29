// The workspace name last used on this device: a convenience only, never state that matters.
const KEY = 'onboarding.workspace';
export function lastWorkspace(): string {
  try { return localStorage.getItem(KEY) ?? ''; } catch { return ''; }
}
export function rememberWorkspace(w: string) {
  try { localStorage.setItem(KEY, w); } catch { /* private window: fine */ }
}
