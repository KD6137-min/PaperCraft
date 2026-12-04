// Resolve under this editor, not the host website's root API namespace.
export function apiUrl(path, moduleUrl = import.meta.url) {
  const source=new URL(moduleUrl);
  if(/\/assets\/[a-f0-9]{24}\/[^/]+$/.test(source.pathname))moduleUrl=new URL('../../',source).href;
  return new URL(path.replace(/^\/+/, ""), moduleUrl).href;
}
