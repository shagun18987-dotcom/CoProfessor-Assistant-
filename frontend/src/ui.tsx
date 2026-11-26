import { ReactNode, useEffect, useState } from "react";
import { J } from "./api";

export function Badge({ children, tone = "gray" }: { children: ReactNode; tone?: "gray" | "green" | "amber" | "red" | "blue" }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => { const h = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h); }, [onClose]);
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={title}>
        <div className="row between"><h3>{title}</h3><button className="ghost" onClick={onClose} aria-label="Close">✕</button></div>
        {children}
      </div>
    </div>
  );
}

/** Citation chips. Labels come from the database; an item with no grounding is labelled as a model suggestion. */
export function Cites({ item, cites }: { item: J; cites: Record<string, J> }) {
  const [open, setOpen] = useState<J>(null);
  const ids: number[] = item?.grounding ?? [];
  if (!ids.length) return item?.grounded === false ? <span className="suggest">Model suggestion — not from your sources</span> : null;
  return (
    <span className="cites">
      {ids.map((id) => {
        const c = cites?.[String(id)];
        return c ? <button key={id} className="chip" onClick={() => setOpen(c)} title={c.label}>p. {c.page}</button> : null;
      })}
      {open && <Modal title={open.label} onClose={() => setOpen(null)}><blockquote>{open.text}</blockquote></Modal>}
    </span>
  );
}

export function CiteList({ cites }: { cites: J[] }) {
  const [open, setOpen] = useState<J>(null);
  if (!cites?.length) return null;
  return (
    <div className="cites">
      {cites.map((c) => <button key={c.chunk_id} className="chip" onClick={() => setOpen(c)} title={c.label}>{c.source} · p. {c.page}</button>)}
      {open && <Modal title={open.label} onClose={() => setOpen(null)}><blockquote>{open.text}</blockquote></Modal>}
    </div>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setLoading(true);
    fn().then((d) => { if (live) { setData(d); setError(""); } }).catch((e) => live && setError(e.message)).finally(() => live && setLoading(false));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1), setData };
}

export function Err({ msg }: { msg: string }) { return msg ? <div className="err" role="alert">{msg}</div> : null; }

export function Busy({ on, children }: { on: boolean; children: ReactNode }) { return <>{on ? <span className="spin" aria-label="working" /> : null}{children}</>; }

export const fmtDate = (d?: string | null) => (d ? new Date(d + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—");
