import { useState } from "react";
import { api, J } from "../api";
import { Badge, Err, fmtDate, useAsync } from "../ui";

export default function Timeline({ course }: { course: J }) {
  const r = useAsync<J>(() => api.get(`/api/courses/${course.id}/reminders`), [course.id]);
  const tasks = useAsync<J[]>(() => api.get(`/api/courses/${course.id}/tasks`), [course.id]);
  const [f, setF] = useState({ title: "", due_date: "", kind: "task" });
  const [err, setErr] = useState("");
  const refresh = () => { r.reload(); tasks.reload(); };
  const row = (t: J) => (
    <div key={t.id} className={`task ${t.status === "done" ? "done" : ""}`}>
      <input type="checkbox" checked={t.status === "done"} onChange={async (e) => { await api.patch(`/api/courses/${course.id}/tasks/${t.id}`, { status: e.target.checked ? "done" : "open" }); refresh(); }} aria-label={`Mark ${t.title} done`} />
      <div className="grow"><b>{t.title}</b> <Badge tone={t.kind === "exam" ? "red" : t.kind === "quiz" || t.kind === "assignment" ? "blue" : "gray"}>{t.kind}</Badge>{t.auto && <Badge tone="amber">auto</Badge>}</div>
      <small className="muted">{fmtDate(t.due_date)}</small>
      <button className="mini ghost" onClick={async () => { await api.del(`/api/courses/${course.id}/tasks/${t.id}`); refresh(); }} aria-label="Delete task">✕</button>
    </div>
  );
  const d = r.data;
  return (
    <div className="stack">
      {d && <div className="card"><h3>Reminders</h3><p>{d.summary}</p>
        {d.overdue.length > 0 && <><h4 className="bad">Overdue</h4>{d.overdue.map((t: J) => <div key={t.id} className="rem bad"><b>{t.title}</b> — {Math.abs(t.days)} days overdue</div>)}</>}
        {d.due_soon.length > 0 && <><h4>Next 7 days</h4>{d.due_soon.map((t: J) => <div key={t.id} className="rem"><b>{t.title}</b> — {t.days === 0 ? "today" : `in ${t.days} day${t.days === 1 ? "" : "s"}`}</div>)}</>}
        {d.lectures_without_plan.length > 0 && <><h4>Lectures coming up without a plan</h4>{d.lectures_without_plan.map((l: J) => <div key={l.lecture_id} className="rem warn"><b>Lecture {l.seq_no}: {l.topic}</b> — {fmtDate(l.date)}</div>)}</>}
      </div>}
      <form className="card row" onSubmit={async (e) => { e.preventDefault(); setErr(""); try { await api.post(`/api/courses/${course.id}/tasks`, { ...f, due_date: f.due_date || null }); setF({ title: "", due_date: "", kind: "task" }); refresh(); } catch (x: J) { setErr(x.message); } }}>
        <input className="grow" required placeholder="Add a quiz, assignment, exam or task…" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} aria-label="Task title" />
        <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{["task", "quiz", "assignment", "exam"].map((k) => <option key={k}>{k}</option>)}</select>
        <input type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} aria-label="Due date" /><button>Add</button>
      </form>
      <small className="muted">Quizzes, assignments and exams automatically get preparation reminders ahead of the due date.</small><Err msg={err} />
      <div className="card"><h3>All tasks</h3>{tasks.data?.length ? tasks.data.map(row) : <span className="muted">Nothing yet.</span>}</div>
    </div>
  );
}
