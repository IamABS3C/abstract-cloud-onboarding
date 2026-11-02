// Renders the discovery report's sheet banners with the Launch Control banner builder (same look as the onboarding tracker).
// node make_banners.cjs "<customer name>" <outDir> <YYYY-MM-DD> [sample]
const fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const R = '/Users/mherbert/Documents/GitHub/abstract-customer-os/';
const LOGO = fs.readFileSync('/Users/mherbert/.claude/projects/-Users-mherbert/memory/assets/abstract-logo-white.svg', 'utf8');
const MARK = fs.readFileSync('/Users/mherbert/.claude/projects/-Users-mherbert/memory/assets/abstract-logo-mark.svg', 'utf8');
globalThis.MC = { lib: { publish: require(R + 'apps/mission-control/src/lib/publish.js'), paths: require(R + 'apps/mission-control/src/lib/paths.js') }, LOGO_WHITE: LOGO, LOGO_MARK: MARK };
const V = require(R + 'apps/mission-control/src/lib/visuals.js');
const [name, outDir, today, sample] = process.argv.slice(2);
const L = { cid: 'customer', customer: { name }, today };
const tag = sample === 'sample' ? 'SAMPLE DATA, not for sharing' : null;
const BANNERS = [['overview', 'Sentinel discovery', 'What the workspace collects, costs and detects'],
  ['tables', 'Tables and decisions', 'One row per table, with a suggested route to discuss'],
  ['devices', 'Devices sending to Sentinel', 'One row per CEF product and Syslog host'],
  ['connectors', 'Connectors and collection', 'Data connectors, health, agents and collection rules'],
  ['detections', 'Detections', 'Analytics rules and the tables they read']];
fs.mkdirSync(outDir, { recursive: true });
for (const [key, title, sub] of BANNERS) {
  const f = path.join(outDir, `banner-${key}.svg`);
  fs.writeFileSync(f, V.bannerSvg(L, { audience: 'customer', today, logo: LOGO, logoMark: MARK, title, sub: tag || sub }));
  execFileSync('rsvg-convert', ['-z', '2', '-o', f.replace(/\.svg$/, '.png'), f]);
}
console.log('banners in', outDir);
