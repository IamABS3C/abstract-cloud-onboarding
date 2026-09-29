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

/** One file as itself, several as a zip that keeps their repo paths. */
export async function saveFiles(files: { path: string; content: string }[], name: string) {
  if (files.length === 1) return saveBlob(new Blob([files[0]!.content], { type: 'text/plain' }), files[0]!.path.split('/').pop()!);
  const { default: JSZip } = await import('jszip');
  const z = new JSZip();
  for (const f of files) z.file(f.path, f.content);
  saveBlob(await z.generateAsync({ type: 'blob' }), `${name}.zip`);
}
