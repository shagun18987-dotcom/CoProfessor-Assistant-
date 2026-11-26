import { useState } from "react";
import { api, J } from "../api";
import { Err, useAsync } from "../ui";

const pctColor = (p: number) => (p < 50 ? "var(--bad)" : p < 65 ? "var(--warn)" : "var(--good)");

export default function Insights({ course }: { course: J }) {
  const s = useAsync<J>(() => api.get(`/api/courses/${course.id}/analytics`), [course.id]);
  const [ins, setIns] = useState<J>(null);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const [fb, setFb] = useState({ rating: 4, comment: "" });
  const d = s.data;
  if (!d) return <Err msg={s.error} />;
  const maxHist = Math.max(1, ...d.histogram.map((h: J) => h.count));
  return (
    <div className="stack">
      <div className="kpis">
        <div className="kpi"><small>Students</small><b>{d.n_students}</b></div>
        <div className="kpi"><small>Class average</small><b>{d.class_mean_pct.toFixed(0)}%</b></div>
        <div className="kpi"><small>Median</small><b>{d.class_median_pct.toFixed(0)}%</b></div>
        <div className="kpi"><small>Lecture rating</small><b>{d.rating_mean ? d.rating_mean.toFixed(1) : "—"}<small>/5</small></b></div>
        <div className="kpi"><small>At risk (&lt;40%)</small><b>{d.at_risk.length}</b></div>
      </div>
      <div className="card row between"><div><h3>AI insights</h3><small className="muted">Statistics are computed in code; the model only explains them.</small></div>
        <button disabled={busy} onClick={async () => { setBusy(true); setErr(""); try { setIns((await api.post(`/api/courses/${course.id}/analytics/insights`)).narrative); } catch (e: J) { setErr(e.message); } setBusy(false); }}>{busy ? "Analysing…" : "Summarise & suggest improvements"}</button></div>
      <Err msg={err} />
      {ins && <div className="card"><p>{ins.summary}</p><h4>Suggested actions</h4><ul>{ins.suggestions.map((x: string, i: number) => <li key={i}>{x}</li>)}</ul></div>}
      <div className="grid2">
        <div className="card"><h4>Mastery by topic</h4>{d.topics.map((t: J) => <div key={t.topic} className="bar"><span>{t.topic}</span><div className="track"><div style={{ width: `${t.mean_pct}%`, background: pctColor(t.mean_pct) }} /></div><b>{t.mean_pct.toFixed(0)}%</b></div>)}{!d.topics.length && <span className="muted">No graded submissions yet.</span>}</div>
        <div className="card"><h4>Score distribution</h4><div className="hist">{d.histogram.map((h: J) => <div key={h.bucket}><div className="hb" style={{ height: `${(h.count / maxHist) * 100}%` }}>{h.count || ""}</div><small>{h.bucket}</small></div>)}</div></div>
      </div>
      <div className="grid2">
        <div className="card"><h4>Hardest questions</h4><table><tbody>{d.items.slice(0, 5).map((i: J) => <tr key={`${i.assessment_id}-${i.item_id}`}><td>{i.question.slice(0, 80)}</td><td className="right">{(i.p_value * 100).toFixed(0)}% correct{i.top_distractor ? ` · wrong pick ${i.top_distractor}` : ""}{i.discrimination !== null ? ` · D=${i.discrimination.toFixed(2)}` : ""}</td></tr>)}</tbody></table>
          <small className="muted">D = discrimination (top 27% vs bottom 27%). Low or negative D flags a confusing question.</small></div>
        <div className="card"><h4>Commonly missed ideas</h4>{d.missing.length ? <p>{d.missing.map((m: string) => <span className="chip static" key={m}>{m}</span>)}</p> : <span className="muted">—</span>}
          <h4>Feedback themes</h4>{d.themes.length ? <p>{d.themes.map(([k, v]: [string, number]) => <span className="chip static" key={k}>{k} · {v}</span>)}</p> : <span className="muted">No comments yet.</span>}
          <h4>Lecture ratings</h4>{d.lecture_ratings.map((l: J) => <div key={l.lecture_id} className="bar"><span>{l.seq_no}. {l.topic}</span><div className="track"><div style={{ width: `${(l.mean / 5) * 100}%`, background: pctColor(l.mean * 20) }} /></div><b>{l.mean.toFixed(1)}</b></div>)}</div>
      </div>
      {d.at_risk.length > 0 && <div className="card"><h4>Students who may need support</h4><p>{d.at_risk.map((a: J) => <span className="chip static" key={a.student}>{a.student} · {a.pct.toFixed(0)}%</span>)}</p></div>}
      <form className="card row" onSubmit={async (e) => { e.preventDefault(); await api.post(`/api/courses/${course.id}/feedback`, fb); setFb({ rating: 4, comment: "" }); s.reload(); }}>
        <b>Add feedback:</b><select value={fb.rating} onChange={(e) => setFb({ ...fb, rating: +e.target.value })}>{[1, 2, 3, 4, 5].map((r) => <option key={r}>{r}</option>)}</select>
        <input className="grow" placeholder="Student comment…" value={fb.comment} onChange={(e) => setFb({ ...fb, comment: e.target.value })} /><button className="mini">Add</button>
      </form>
    </div>
  );
}
