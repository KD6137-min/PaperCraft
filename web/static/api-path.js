// Resolve under this editor, not the host website's root API namespace.
export function apiUrl(path, moduleUrl = import.meta.url) {
  return new URL(path.replace(/^\/+/, ""), moduleUrl).href;
}
