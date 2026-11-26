import { useState } from "react";
import { api, J } from "../api";
import { Badge, Err, fmtDate, useAsync } from "../ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function Schedule({ course, onSaved }: { course: J; onSaved: () => void }) {
  const lectures = useAsync<J[]>(() => api.get(`/api/courses/${course.id}/lectures`), [course.id]);
  const [cal, setCal] = useState({ start_date: course.start_date ?? "", end_date: course.end_date ?? "", class_weekdays: course.class_weekdays as number[], blocked_dates: (course.blocked_dates ?? []) as J[] });
  const [rc, setRc] = useState({ blocked: "", reason: "holiday", missed: [] as number[], new_duration: "" });
  const [preview, setPreview] = useState<J>(null);
  const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const body = (apply: boolean) => ({ blocked_dates: rc.blocked ? [rc.blocked] : [], reason: rc.reason, missed_lecture_ids: rc.missed, new_duration: rc.new_duration ? +rc.new_duration : null, apply });
  const run = async (apply: boolean) => {
    setErr(""); setMsg("");
    try { const r = await api.post(`/api/courses/${course.id}/recalibrate`, body(apply)); setPreview(r); if (apply) { setMsg("Schedule applied."); lectures.reload(); onSaved(); } } catch (e: J) { setErr(e.message); }
  };
  return (
    <div className="stack">
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); setErr(""); setMsg(""); try { await api.patch(`/api/courses/${course.id}`, { ...cal, start_date: cal.start_date || null, end_date: cal.end_date || null, blocked_dates: cal.blocked_dates.map((b) => ({ date: b.date, reason: b.reason })) }); setMsg("Calendar saved."); onSaved(); } catch (x: J) { setErr(x.message); } }}>
        <h3>Teaching calendar</h3>
        <div className="row"><label>Start date<input type="date" value={cal.start_date} onChange={(e) => setCal({ ...cal, start_date: e.target.value })} /></label>
          <label>End date (optional)<input type="date" value={cal.end_date} onChange={(e) => setCal({ ...cal, end_date: e.target.value })} /></label></div>
        <div className="row">{DAYS.map((d, i) => <label key={d} className="check"><input type="checkbox" checked={cal.class_weekdays.includes(i)} onChange={(e) => setCal({ ...cal, class_weekdays: e.target.checked ? [...cal.class_weekdays, i].sort() : cal.class_weekdays.filter((x) => x !== i) })} />{d}</label>)}</div>
        {cal.blocked_dates.length > 0 && <div>Blocked: {cal.blocked_dates.map((b) => <span className="chip static" key={b.date}>{fmtDate(b.date)} · {b.reason}</span>)}</div>}
        <button type="submit">Save calendar</button>
      </form>
      <div className="card stack">
        <h3>Re-calibrate the schedule</h3>
        <p className="muted small">Deterministic date arithmetic (no model call). Delivered lectures never move; a missed lecture returns to the queue in order; if the rest no longer fit before the end date, the lightest adjacent lectures are merged. Preview first, then apply.</p>
        <div className="row">
          <label>Block a date<input type="date" value={rc.blocked} onChange={(e) => setRc({ ...rc, blocked: e.target.value })} /></label>
          <label>Reason<input value={rc.reason} onChange={(e) => setRc({ ...rc, reason: e.target.value })} /></label>
          <label>New class length (min)<input type="number" min={5} max={300} value={rc.new_duration} onChange={(e) => setRc({ ...rc, new_duration: e.target.value })} placeholder="unchanged" /></label>
        </div>
        <div><b className="small">Mark as missed:</b><div className="checks">{lectures.data?.filter((l) => l.status !== "cancelled" && l.status !== "merged").map((l) => <label key={l.id} className="check"><input type="checkbox" checked={rc.missed.includes(l.id)} onChange={(e) => setRc({ ...rc, missed: e.target.checked ? [...rc.missed, l.id] : rc.missed.filter((x) => x !== l.id) })} />{l.seq_no}. {l.topic}</label>)}</div></div>
        <div className="row"><button onClick={() => run(false)}>Preview changes</button><button className="ghost" disabled={!preview || preview.applied} onClick={() => run(true)}>Apply</button></div>
        <Err msg={err} />{msg && <div className="okmsg">{msg}</div>}
        {preview && <div className="card"><b>{preview.summary}</b>{preview.warnings.map((w: string) => <div className="err" key={w}>{w}</div>)}
          {preview.changes.length > 0 && <table><thead><tr><th>#</th><th>Topic</th><th>Date</th><th>Length</th><th /></tr></thead><tbody>{preview.changes.map((c: J) => <tr key={c.lecture_id}><td>{c.seq_no}</td><td>{c.topic}</td><td>{fmtDate(c.old_date)} → <b>{fmtDate(c.new_date)}</b></td><td>{c.old_duration === c.new_duration ? `${c.new_duration}` : `${c.old_duration} → ${c.new_duration}`}</td><td>{c.status !== c.old_status && <Badge tone="amber">{c.status}</Badge>}</td></tr>)}</tbody></table>}
          {preview.merges.map((m: J) => <p key={m.absorbed} className="small">Merged: {m.topics.join(" + ")}</p>)}
          {preview.spare_dates.length > 0 && <p className="small muted">{preview.spare_dates.length} spare class day(s) — not filled with invented topics.</p>}
        </div>}
      </div>
      <div className="card"><h3>Current schedule</h3><table><tbody>{lectures.data?.map((l) => <tr key={l.id}><td>{l.seq_no}</td><td>{l.topic}</td><td>{fmtDate(l.scheduled_date)}</td><td>{l.duration_min} min</td><td><Badge tone={l.status === "delivered" ? "green" : l.status === "merged" ? "amber" : "gray"}>{l.status}</Badge></td></tr>)}</tbody></table></div>
    </div>
  );
}
