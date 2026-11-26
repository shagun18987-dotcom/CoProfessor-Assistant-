import { useEffect, useRef, useState } from "react";
import { api, J } from "../api";
import { Badge, CiteList } from "../ui";

const SUGGEST = ["What is a deadlock?", "Generate a plan for lecture 3", "Make this 75 minutes", "Draft a quiz on this lecture", "There is a holiday on 2027-01-06", "What's coming up?", "How did the class do?"];

function ResultCard({ r }: { r: J }) {
  if (!r) return null;
  if (r.type === "schedule") return <div className="rescard"><b>Schedule {r.applied ? "applied" : "preview"}:</b> {r.summary}{r.changes.slice(0, 5).map((c: J) => <div key={c.lecture_id} className="small">#{c.seq_no} {c.topic}: {c.old_date ?? "—"} → <b>{c.new_date ?? "—"}</b></div>)}{!r.applied && <div className="small muted">Reply “apply” to commit.</div>}</div>;
  if (r.type === "timeline") return <div className="rescard"><b>{r.summary}</b>{r.due_soon.slice(0, 4).map((t: J) => <div key={t.id} className="small">• {t.title} — {t.days === 0 ? "today" : `in ${t.days}d`}</div>)}</div>;
  if (r.type === "insights") return <div className="rescard">{r.suggestions?.slice(0, 4).map((s: string, i: number) => <div key={i} className="small">• {s}</div>)}</div>;
  if (r.type === "resources") return <div className="rescard">{r.added.length > 0 && <div className="small">Added for approval: {r.added.join("; ")}</div>}{r.rejected.map((x: J, i: number) => <div key={i} className="small err">Not added “{x.title}”: {x.why}</div>)}</div>;
  if (["plan", "support", "trail", "assessment", "task"].includes(r.type)) return <div className="rescard"><Badge tone="green">done</Badge> <span className="small">{r.type === "assessment" ? `Draft assessment created (${r.items} questions) — see Assessments.` : r.type === "task" ? "Task added with prep reminders." : `Updated ${r.type} (v${r.version ?? "new"}) — open the lecture to review.`}</span></div>;
  return null;
}

export default function Chat({ course, lectureId, onChanged }: { course: J; lectureId: number | null; onChanged: () => void }) {
  const [msgs, setMsgs] = useState<J[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { api.get(`/api/courses/${course.id}/chat`).then(setMsgs).catch(() => setMsgs([])); }, [course.id]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy]);

  const send = async (m: string) => {
    if (!m.trim() || busy) return;
    setText(""); setBusy(true);
    setMsgs((x) => [...x, { id: Math.random(), role: "user", content: m }]);
    try {
      const r = await api.post(`/api/courses/${course.id}/chat`, { message: m, lecture_id: lectureId });
      setMsgs((x) => [...x, { id: Math.random(), role: "assistant", content: r.reply, citations: r.citations, result: r.result, action: r.action, clarification: r.clarification }]);
      if (r.action && r.action !== "none") onChanged();
    } catch (e: J) { setMsgs((x) => [...x, { id: Math.random(), role: "assistant", content: `⚠ ${e.message}`, error: true }]); }
    setBusy(false);
  };

  return (
    <aside className="chat">
      <div className="row between chat-h"><b>Assistant</b><button className="mini ghost" onClick={async () => { await api.del(`/api/courses/${course.id}/chat`); setMsgs([]); }}>Clear</button></div>
      <div className="msgs" aria-live="polite">
        {!msgs.length && <div className="muted small">Ask about your material, or tell me what to do: plan a lecture, change its length, draft a quiz, block a holiday, add a deadline. {lectureId ? "" : "Open a lecture so I know which one you mean."}</div>}
        {msgs.map((m) => (
          <div key={m.id} className={`msg ${m.role} ${m.error ? "error" : ""}`}>
            <div className="bubble">{m.content}</div>
            {m.role === "assistant" && <><ResultCard r={m.result} /><CiteList cites={m.citations} />{m.clarification && <div className="clar">❓ {m.clarification}</div>}</>}
          </div>
        ))}
        {busy && <div className="msg assistant"><div className="bubble"><span className="spin" /> thinking…</div></div>}
        <div ref={end} />
      </div>
      <div className="sugg">{SUGGEST.map((s) => <button key={s} className="chip" onClick={() => send(s)}>{s}</button>)}</div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <input className="grow" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask or instruct…" aria-label="Message" /><button disabled={busy}>Send</button>
      </form>
    </aside>
  );
}
