export type J = any;

const KEY = "coprof_token";
export const token = {
  get: () => { try { return localStorage.getItem(KEY); } catch { return null; } },
  set: (t: string) => { try { localStorage.setItem(KEY, t); } catch { /* ignore */ } },
  clear: () => { try { localStorage.removeItem(KEY); } catch { /* ignore */ } },
};

export class ApiError extends Error { constructor(public status: number, msg: string) { super(msg); } }

async function req(method: string, url: string, body?: J, form?: FormData): Promise<J> {
  const headers: Record<string, string> = {};
  const t = token.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(url, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  if (r.status === 401 && !url.includes("/auth/")) { token.clear(); location.reload(); }
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* ignore */ }
    throw new ApiError(r.status, msg);
  }
  return r.status === 204 ? null : r.json();
}

export const api = {
  get: (u: string) => req("GET", u),
  post: (u: string, b: J = {}) => req("POST", u, b),
  patch: (u: string, b: J) => req("PATCH", u, b),
  del: (u: string) => req("DELETE", u),
  upload: (u: string, f: File) => { const fd = new FormData(); fd.append("file", f); return req("POST", u, undefined, fd); },
};
