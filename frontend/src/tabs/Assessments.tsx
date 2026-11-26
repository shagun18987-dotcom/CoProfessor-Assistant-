import { useState } from "react";
import { api, J } from "../api";
import { Badge, Cites, Err, useAsync } from "../ui";

function Detail({ id, reload }: { id: number; reload: () => void }) {
  const a = useAsync<J>(() => api.get(`/api/assessments/${id}`), [id]);
  const subs = useAsync<J[]>(() => api.get(`/api/assessments/${id}/submissions`), [id]);
  const [err, setErr] = useState("");
  const [student, setStudent] = useState("S-demo");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [last, setLast] = useState<J>(null);
  const x = a.data;
  if (!x) return <Err msg={a.error} />;
  const approve = async () => { try { a.setData(await api.patch(`/api/assessments/${id}`, { status: "approved" })); reload(); } catch (e: J) { setErr(e.message); } };
  const del = async (itemId: number) => { try { a.setData(await api.patch(`/api/assessments/${id}`, { items: x.items.filter((i: J) => i.id !== itemId) })); reload(); } catch (e: J) { setErr(e.message); } };
  const edit = async (itemId: number, q: string) => { try { a.setData(await api.patch(`/api/assessments/${id}`, { items: x.items.map((i: J) => (i.id === itemId ? { ...i, question: q } : i)) })); reload(); } catch (e: J) { setErr(e.message); } };
  return (
    <div className="stack">
      <div className="card row between">
        <div><h3>{x.title}</h3><small className="muted">{x.items.length} questions · {x.total_marks} marks · topics: {x.spec.topics?.join(", ")}</small></div>
        <div className="row">{x.status === "approved" ? <Badge tone="green">approved</Badge> : <><Badge tone="amber">draft — review before use</Badge><button onClick={approve}>Approve</button></>}</div>
      </div>
      <Err msg={err} />
      {x.items.map((it: J) => (
        <div className="card" key={it.id}>
          <div className="row between"><b>Q{it.id}. <span contentEditable suppressContentEditableWarning onBlur={(e) => e.currentTarget.innerText !== it.question && edit(it.id, e.currentTarget.innerText)}>{it.question}</span></b>
            <span><Badge>{it.type}</Badge> <Badge tone={it.difficulty === "hard" ? "red" : it.difficulty === "easy" ? "green" : "amber"}>{it.difficulty}</Badge> <Badge tone="blue">{it.bloom}</Badge> <small>{it.marks} mk</small> <button className="mini danger" onClick={() => del(it.id)}>Remove</button></span></div>
          {it.options?.length > 0 && <ol type="A" className="opts">{it.options.map((o: string, i: number) => <li key={i} className={"ABCD"[i] === it.answer ? "correct" : ""}>{o}</li>)}</ol>}
          <details><summary>Answer key &amp; rubric</summary>
            <p><b>Answer:</b> {it.answer}</p>{it.explanation && <p className="muted">{it.explanation}</p>}
            {it.rubric?.length > 0 && <ul>{it.rubric.map((r: J, i: number) => <li key={i}>{r.criterion} — {r.points} pt</li>)}</ul>}
            {it.keywords?.length > 0 && <p className="small muted">Key ideas: {it.keywords.join(", ")}</p>}
          </details>
          <div className="row between"><small className="muted">Topic: {it.topic}</small><Cites item={it} cites={x.citations} /></div>
        </div>
      ))}
      {x.status === "approved" && (
        <div className="card stack"><h4>Try it: submit a student's answers (auto-graded; subjective answers use rubric + model answer)</h4>
          <label>Student id<input value={student} onChange={(e) => setStudent(e.target.value)} /></label>
          {x.items.map((it: J) => it.type === "mcq" ? (
            <label key={it.id}>Q{it.id} (letter)<select value={answers[it.id] ?? ""} onChange={(e) => setAnswers({ ...answers, [it.id]: e.target.value })}><option value="">—</option>{"ABCD".split("").slice(0, it.options.length).map((l) => <option key={l}>{l}</option>)}</select></label>
          ) : <label key={it.id}>Q{it.id}<textarea value={answers[it.id] ?? ""} onChange={(e) => setAnswers({ ...answers, [it.id]: e.target.value })} /></label>)}
          <button onClick={async () => { setErr(""); try { setLast(await api.post(`/api/assessments/${id}/submissions`, { student_ref: student, answers })); subs.reload(); reload(); } catch (e: J) { setErr(e.message); } }}>Submit &amp; grade</button>
          {last && <div className="card"><b>Score {last.score} / {last.max_score}</b>{Object.entries(last.result).map(([k, v]: [string, J]) => <p key={k} className="small"><b>Q{k}:</b> {v.score}/{v.max} — {v.feedback}</p>)}</div>}
        </div>
      )}
      {subs.data && subs.data.length > 0 && (
        <div className="card"><h4>Submissions ({subs.data.length})</h4>
          <table><thead><tr><th>Student</th><th>Score</th><th /></tr></thead><tbody>{subs.data.slice(-12).reverse().map((s: J) => <tr key={s.id}><td>{s.student_ref}</td><td>{s.score} / {s.max_score} ({Math.round((s.score / s.max_score) * 100)}%)</td><td>
            <details><summary>review</summary>{Object.entries(s.result).filter(([, v]: [string, J]) => v.type !== "mcq").map(([k, v]: [string, J]) => (
              <div key={k} className="small"><b>Q{k}</b> “{(s.answers[k] ?? "").slice(0, 120)}” → <input type="number" step="0.5" min={0} max={v.max} defaultValue={v.score} style={{ width: 60 }}
                onBlur={async (e) => { await api.patch(`/api/submissions/${s.id}`, { item_id: k, score: +e.target.value }); subs.reload(); }} /> / {v.max} {v.reviewed && <Badge tone="green">reviewed</Badge>}<br /><span className="muted">{v.feedback}</span></div>))}</details></td></tr>)}</tbody></table></div>
      )}
    </div>
  );
}

export default function Assessments({ course }: { course: J }) {
  const list = useAsync<J[]>(() => api.get(`/api/courses/${course.id}/assessments`), [course.id]);
  const lectures = useAsync<J[]>(() => api.get(`/api/courses/${course.id}/lectures`), [course.id]);
  const [sel, setSel] = useState<number | null>(null);
  const [topics, setTopics] = useState<string[]>([]);
  const [n, setN] = useState({ mcq: 6, short: 2, long: 1 });
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const gen = async () => {
    setBusy(true); setErr("");
    try { const a = await api.post(`/api/courses/${course.id}/assessments`, { topics, ...n }); list.reload(); setSel(a.id); } catch (e: J) { setErr(e.message); }
    setBusy(false);
  };
  const active = sel ?? list.data?.[0]?.id ?? null;
  return (
    <div className="split">
      <div className="lec-list">
        <div className="card stack">
          <h4>Generate assessment</h4>
          <small className="muted">Pick topics (lectures); questions are drafted from your material, with answer keys and rubrics. You review, edit and approve.</small>
          <div className="checks">{lectures.data?.map((l) => <label key={l.id} className="check"><input type="checkbox" checked={topics.includes(l.topic)} onChange={(e) => setTopics(e.target.checked ? [...topics, l.topic] : topics.filter((t) => t !== l.topic))} />{l.topic}</label>)}</div>
          <div className="row">{(["mcq", "short", "long"] as const).map((k) => <label key={k}>{k.toUpperCase()}<input type="number" min={0} max={40} value={n[k]} onChange={(e) => setN({ ...n, [k]: +e.target.value })} /></label>)}</div>
          <button disabled={!topics.length || busy} onClick={gen}>{busy ? "Drafting…" : "Draft assessment"}</button><Err msg={err} />
        </div>
        {list.data?.map((a) => <button key={a.id} className={`lec ${a.id === active ? "on" : ""}`} onClick={() => setSel(a.id)}><b>{a.title}</b><br /><small className="muted">{a.n_items} Qs · {a.total_marks} mk · {a.n_submissions} submissions · <Badge tone={a.status === "approved" ? "green" : "amber"}>{a.status}</Badge></small></button>)}
      </div>
      <div className="lec-detail">{active ? <Detail key={active} id={active} reload={list.reload} /> : <div className="empty">No assessments yet — draft one on the left.</div>}</div>
    </div>
  );
}
