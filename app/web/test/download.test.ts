import { expect, it } from 'vitest';
import { SHELL, svgDataUrl } from '../src/download';

it('encodes any SVG, unicode included, as a data URL the CSP allows', () => {
  const u = svgDataUrl('<svg xmlns="http://www.w3.org/2000/svg"><text>Event Hub → Abstract</text></svg>');
  expect(u.startsWith('data:image/svg+xml;base64,')).toBe(true);
  expect(new TextDecoder().decode(Uint8Array.from(atob(u.split(',')[1]!), (c) => c.charCodeAt(0)))).toContain('→ Abstract');
});

it('opens each cloud shell at its own address', () => {
  expect(SHELL.aws.url('eu-west-1')).toBe('https://eu-west-1.console.aws.amazon.com/cloudshell/home?region=eu-west-1');
  expect(SHELL.azure.url('x')).toBe('https://shell.azure.com/bash');
  expect(SHELL.gcp.url('x')).toBe('https://shell.cloud.google.com/?show=terminal');
});
