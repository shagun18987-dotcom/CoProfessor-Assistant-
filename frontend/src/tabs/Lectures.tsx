import { useState } from "react";
import { api, J } from "../api";
import { Badge, Cites, Err, fmtDate, useAsync } from "../ui";

const KINDS = ["recap", "concept", "example", "activity", "check", "summary"];

function Plan({ lecture, reload }: { lecture: J; reload: () => void }) {
  const plan = useAsync<J>(() => api.get(`/api/lectures/${lecture.id}/plan`), [lecture.id, lecture.duration_min]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState<J>({});
  const p = plan.data;
  const c = p?.content;
  const run = async (fn: () => Promise<J>) => { setBusy(true); setErr(""); try { plan.setData(await fn()); reload(); } catch (e: J) { setErr(e.message); } setBusy(false); };

  return (
    <div className="stack">
      <div className="row between">
        <div>{p ? <><Badge tone="blue">v{p.version}</Badge> <Badge>{p.origin}</Badge> <small className="muted">{p.model}</small></> : <span className="muted">No plan yet.</span>}</div>
        <button disabled={busy} onClick={() => run(() => api.post(`/api/lectures/${lecture.id}/plan/generate`))}>{busy ? "Working…" : p ? "Regenerate plan" : "Generate lecture plan"}</button>
      </div>
      <Err msg={err} />
      {c && <>
        <div className="card">
          <p>{c.summary}</p>
          <div className="timebar" aria-label="time allocation">
            {c.segments.map((s: J) => <div key={s.ordinal} className={`seg k-${s.kind}`} style={{ flex: s.minutes }} title={`${s.title} — ${s.minutes} min`}>{s.minutes >= 6 ? `${s.minutes}′` : ""}</div>)}
          </div>
          <small className="muted">{c.total_min} of {lecture.duration_min} minutes allocated {c.total_min === lecture.duration_min ? "✓" : "⚠"}</small>
        </div>
        {c.clarifications?.length > 0 && <div className="card warn"><b>I need more information</b><ul>{c.clarifications.map((q: string, i: number) => <li key={i}>{q}</li>)}</ul></div>}
        <div className="grid2">
          <div className="card"><h4>Learning objectives</h4><ul>{c.learning_objectives.map((o: string, i: number) => <li key={i}>{o}</li>)}</ul></div>
          <div className="card"><h4>Prerequisites</h4>{c.prerequisites.length ? <ul>{c.prerequisites.map((o: string, i: number) => <li key={i}>{o}</li>)}</ul> : <span className="muted">None listed</span>}</div>
        </div>
        <div className="card">
          <h4>Segments <small className="muted">— edit text, pin minutes (others rebalance), or drop. Every change saves a new version.</small></h4>
          {c.segments.map((s: J) => (
            <div key={s.ordinal} className={`segrow k-${s.kind}`}>
              <div className="segmin">
                <input type="number" min={1} max={300} defaultValue={s.minutes} key={`${p.version}-${s.ordinal}-${s.minutes}`} aria-label={`Minutes for ${s.title}`}
                  onBlur={(e) => +e.target.value !== s.minutes && run(() => api.patch(`/api/lectures/${lecture.id}/plan`, { edits: [{ ordinal: s.ordinal, minutes: +e.target.value }] }))} />
                <small>min{s.pinned ? " 📌" : ""}</small>
              </div>
              <div className="grow">
                {editing === s.ordinal ? (
                  <div className="stack">
                    <div className="row"><input className="grow" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
                      <select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value })}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></div>
                    <textarea value={draft.body} onChange={(e) => setDraft({ ...draft, body: e.target.value })} />
                    <div className="row"><button className="mini" onClick={async () => { await run(() => api.patch(`/api/lectures/${lecture.id}/plan`, { edits: [{ ordinal: s.ordinal, ...draft }] })); setEditing(null); }}>Save</button>
                      <button className="mini ghost" onClick={() => setEditing(null)}>Cancel</button></div>
                  </div>
                ) : (
                  <>
                    <div className="row between"><b>{s.ordinal}. {s.title}</b><span><Badge>{s.kind}</Badge>{" "}
                      <button className="mini ghost" onClick={() => { setEditing(s.ordinal); setDraft({ title: s.title, body: s.body, kind: s.kind }); }}>Edit</button>{" "}
                      <button className="mini danger" onClick={() => c.segments.length > 1 && run(() => api.patch(`/api/lectures/${lecture.id}/plan`, { drop: [s.ordinal] }))}>Drop</button></span></div>
                    <p>{s.body}</p><Cites item={s} cites={p.citations} />
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
        {c.misconceptions.length > 0 && <div className="card"><h4>Likely misconceptions</h4>{c.misconceptions.map((m: J, i: number) => <p key={i}>{m.text} <Cites item={m} cites={p.citations} /></p>)}</div>}
      </>}
    </div>
  );
}

function Support({ lecture, reload }: { lecture: J; reload: () => void }) {
  const s = useAsync<J>(() => api.get(`/api/lectures/${lecture.id}/teaching-support`), [lecture.id]);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const c = s.data?.content, cit = s.data?.citations;
  return (
    <div className="stack">
      <div className="row between"><span className="muted">{s.data ? `v${s.data.version} · ${s.data.model}` : "Not generated yet."}</span>
        <button disabled={busy} onClick={async () => { setBusy(true); setErr(""); try { s.setData(await api.post(`/api/lectures/${lecture.id}/teaching-support/generate`)); reload(); } catch (e: J) { setErr(e.message); } setBusy(false); }}>{busy ? "Working…" : s.data ? "Regenerate" : "Generate teaching support"}</button></div>
      <Err msg={err} />
      {c && <>
        <div className="card"><h4>Industry applications</h4>{c.industry_applications.map((x: J, i: number) => <div key={i} className="item"><b>{x.title}</b><p>{x.body}</p><Cites item={x} cites={cit} /></div>)}</div>
        <div className="card"><h4>Classroom activities</h4>{c.activities.map((x: J, i: number) => <div key={i} className="item"><b>{x.title}</b> <Badge tone="blue">{x.format}</Badge> <small className="muted">{x.minutes} min</small><p>{x.instructions}</p><Cites item={x} cites={cit} /></div>)}</div>
        <div className="card"><h4>Interactive presentation techniques</h4>{c.presentation_techniques.map((x: J, i: number) => <div key={i} className="item"><b>{x.title}</b><p>{x.body}</p></div>)}</div>
        <div className="card"><h4>Alternative explanations</h4>{c.alternative_explanations.map((x: J, i: number) => <div key={i} className="item"><b>{x.concept}</b><p>{x.explanation}</p>{x.analogy && <p className="analogy">Analogy: {x.analogy}</p>}<Cites item={x} cites={cit} /></div>)}</div>
      </>}
    </div>
  );
}

function Trail({ lecture, reload }: { lecture: J; reload: () => void }) {
  const t = useAsync<J>(() => api.get(`/api/lectures/${lecture.id}/trail`), [lecture.id]);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const c = t.data?.content, cit = t.data?.citations;
  return (
    <div className="stack">
      <div className="row between"><span className="muted">Pre-class teasers → post-class summary → practice → connections. {t.data ? `v${t.data.version}` : ""}</span>
        <button disabled={busy} onClick={async () => { setBusy(true); setErr(""); try { t.setData(await api.post(`/api/lectures/${lecture.id}/trail/generate`)); reload(); } catch (e: J) { setErr(e.message); } setBusy(false); }}>{busy ? "Working…" : t.data ? "Regenerate trail" : "Build learning trail"}</button></div>
      <Err msg={err} />
      {c && <>
        <div className="card"><h4>Before class — teasers</h4>{c.pre_class_teasers.map((x: J, i: number) => <div key={i} className="item"><p><b>{x.question}</b></p><small className="muted">Hint: {x.hint}</small></div>)}</div>
        <div className="card"><h4>After class — summary</h4><p>{c.post_class_summary}</p><ul>{c.key_points.map((k: J, i: number) => <li key={i}>{k.text} <Cites item={k} cites={cit} /></li>)}</ul></div>
        <div className="card"><h4>Practice</h4>{c.practice.map((x: J, i: number) => <details key={i}><summary><b>{x.question}</b> <Badge tone={x.difficulty === "hard" ? "red" : x.difficulty === "easy" ? "green" : "amber"}>{x.difficulty}</Badge></summary><p>{x.answer}</p><Cites item={x} cites={cit} /></details>)}</div>
        <div className="card"><h4>Connections</h4>{c.connections.length ? c.connections.map((x: J, i: number) => <p key={i}><b>{x.topic}</b> — {x.relation}</p>) : <span className="muted">No related lectures found.</span>}</div>
        {c.further_reading.length > 0 && <div className="card"><h4>Further reading (your approved references)</h4>{c.further_reading.map((x: J, i: number) => <p key={i}>{x.text}</p>)}</div>}
      </>}
    </div>
  );
}

function Details({ lecture, reload }: { lecture: J; reload: () => void }) {
  const [f, setF] = useState({ topic: lecture.topic, duration_min: lecture.duration_min, scheduled_date: lecture.scheduled_date ?? "", notes: lecture.notes, student_level: lecture.student_level, status: lecture.status });
  const [err, setErr] = useState(""); const [ok, setOk] = useState(false);
  return (
    <form className="card stack" onSubmit={async (e) => { e.preventDefault(); setErr(""); setOk(false); try { await api.patch(`/api/lectures/${lecture.id}`, { ...f, scheduled_date: f.scheduled_date || null }); setOk(true); reload(); } catch (x: J) { setErr(x.message); } }}>
      <label>Topic<input value={f.topic} onChange={(e) => setF({ ...f, topic: e.target.value })} /></label>
      <div className="row">
        <label>Duration (min)<input type="number" min={5} max={300} value={f.duration_min} onChange={(e) => setF({ ...f, duration_min: +e.target.value })} /></label>
        <label>Date<input type="date" value={f.scheduled_date} onChange={(e) => setF({ ...f, scheduled_date: e.target.value })} /></label>
        <label>Status<select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>{["planned", "delivered", "cancelled", "merged"].map((s) => <option key={s}>{s}</option>)}</select></label>
      </div>
      <label>Student level (overrides course)<input value={f.student_level} onChange={(e) => setF({ ...f, student_level: e.target.value })} /></label>
      <label>Notes for the planner<textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} placeholder="e.g. include a worked numerical example; students struggled with the last topic" /></label>
      <p className="muted small">Changing the duration re-fits the stored plan so it never disagrees with the class length.</p>
      <Err msg={err} />{ok && <div className="okmsg">Saved.</div>}
      <div className="row"><button type="submit">Save</button>
        <button type="button" className="danger" onClick={async () => { if (confirm("Delete this lecture and its plans?")) { await api.del(`/api/lectures/${lecture.id}`); reload(); } }}>Delete lecture</button></div>
    </form>
  );
}

export default function Lectures({ course, focus, setFocus }: { course: J; focus: number | null; setFocus: (n: number | null) => void }) {
  const list = useAsync<J[]>(() => api.get(`/api/courses/${course.id}/lectures`), [course.id]);
  const [sub, setSub] = useState<"Plan" | "Teaching support" | "Learning trail" | "Details">("Plan");
  const [topic, setTopic] = useState(""); const [err, setErr] = useState("");
  const sel = list.data?.find((l) => l.id === focus) ?? null;
  const tone = (s: string) => (s === "delivered" ? "green" : s === "cancelled" ? "red" : s === "merged" ? "amber" : "gray");
  return (
    <div className="split">
      <div className="lec-list">
        {list.data?.map((l) => (
          <button key={l.id} className={`lec ${l.id === focus ? "on" : ""}`} onClick={() => setFocus(l.id)}>
            <div className="row between"><b>{l.seq_no}. {l.topic}</b><Badge tone={tone(l.status)}>{l.status}</Badge></div>
            <small className="muted">{fmtDate(l.scheduled_date)} · {l.duration_min} min {l.has_plan ? "· 📋" : ""}{l.has_support ? "💡" : ""}{l.has_trail ? "🧭" : ""}</small>
          </button>
        ))}
        <form className="row" onSubmit={async (e) => { e.preventDefault(); if (!topic.trim()) return; setErr(""); try { const l = await api.post(`/api/courses/${course.id}/lectures`, { topic }); setTopic(""); list.reload(); setFocus(l.id); } catch (x: J) { setErr(x.message); } }}>
          <input className="grow" value={topic} placeholder="Add lecture topic…" onChange={(e) => setTopic(e.target.value)} aria-label="New lecture topic" /><button className="mini">Add</button>
        </form><Err msg={err || list.error} />
      </div>
      <div className="lec-detail">
        {!sel ? <div className="empty">Select a lecture to plan it, or ask the assistant on the right.</div> : (
          <>
            <h2>{sel.seq_no}. {sel.topic}{sel.merged_topics?.length > 1 && <small> (merged)</small>}</h2>
            <nav className="subtabs">{(["Plan", "Teaching support", "Learning trail", "Details"] as const).map((t) => <button key={t} className={t === sub ? "on" : ""} onClick={() => setSub(t)}>{t}</button>)}</nav>
            {sub === "Plan" && <Plan key={sel.id} lecture={sel} reload={list.reload} />}
            {sub === "Teaching support" && <Support key={sel.id} lecture={sel} reload={list.reload} />}
            {sub === "Learning trail" && <Trail key={sel.id} lecture={sel} reload={list.reload} />}
            {sub === "Details" && <Details key={sel.id} lecture={sel} reload={() => { list.reload(); }} />}
          </>
        )}
      </div>
    </div>
  );
}
