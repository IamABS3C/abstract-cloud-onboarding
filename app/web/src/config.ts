export interface AppConfig { apiUrl: string; authority: string; clientId: string; domain: string; stage: string; launchBucketUrl: string }

let cfg: AppConfig | null = null;
/** Runtime config written by scripts/deploy-web.ts, so one build serves any stack. */
export async function loadConfig(): Promise<AppConfig> {
  if (cfg) return cfg;
  const r = await fetch('/config.json', { cache: 'no-store' });
  if (!r.ok) throw new Error('This site has no config.json. Deploy it with scripts/deploy-web.ts.');
  cfg = (await r.json()) as AppConfig;
  return cfg;
}
export const config = (): AppConfig | null => cfg;
