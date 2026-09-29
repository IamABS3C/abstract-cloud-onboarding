// Downloads and deploy links. The zips are built with the catalog and served through short-lived
// presigned links, so a download, a cloud shell command and a Launch Stack all use the same file.
import { api } from './api';
import type { Catalog, Cloud } from './catalog';

export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Navigate to a presigned link; the browser saves it (the link sets Content-Disposition). */
export function go(url: string) { window.location.assign(url); }

export const SHELL: Record<Cloud, { label: string; url: (region: string) => string }> = {
  aws: { label: 'Open AWS CloudShell', url: (r) => `https://${r}.console.aws.amazon.com/cloudshell/home?region=${r}` },
  azure: { label: 'Open Azure Cloud Shell', url: () => 'https://shell.azure.com/bash' },
  gcp: { label: 'Open in Cloud Shell', url: () => 'https://shell.cloud.google.com/?show=terminal' },
};

/** An SVG as a data: URL (the site's CSP allows data: images and nothing else remote). */
export function svgDataUrl(svg: string): string {
  const bytes = new TextEncoder().encode(svg);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return `data:image/svg+xml;base64,${btoa(bin)}`;
}

export async function downloadDoc(path: string, _c: Catalog) {
  const { files } = await api.files([path]);
  saveBlob(new Blob([files[0]!.content], { type: 'text/markdown' }), path.split('/').pop()!);
}
