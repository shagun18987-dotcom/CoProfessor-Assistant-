import { useEffect, useRef, useState } from "react";
import { api, J } from "../api";
import { Badge, Err, useAsync } from "../ui";

export default function Materials({ course }: { course: J }) {
  const list = useAsync<J[]>(() => api.get(`/api/courses/${course.id}/materials`), [course.id]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState({ type: "book", title: "", identifier: "" });
  const input = useRef<HTMLInputElement>(null);

  // poll while anything is still being indexed
  const pending = list.data?.some((s) => s.status === "pending" || s.status === "processing");
  useEffect(() => { if (!pending) return; const t = setInterval(list.reload, 1500); return () => clearInterval(t); }, [pending]);  // eslint-disable-line

  const upload = async (files: FileList | null) => {
    if (!files) return;
    setBusy(true); setErr("");
    for (const f of Array.from(files)) { try { await api.upload(`/api/courses/${course.id}/materials`, f); } catch (e: J) { setErr(`${f.name}: ${e.message}`); } }
    setBusy(false); list.reload();
  };
  const tone = (s: string) => (s === "indexed" ? "green" : s === "failed" ? "red" : "amber");

  return (
    <div className="stack">
      <div className="card drop" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); upload(e.dataTransfer.files); }}>
        <p><b>Course knowledge base.</b> Drop PDF, DOCX, PPTX, TXT or MD files here. Every answer and plan cites these sources by exact page.</p>
        <button onClick={() => input.current?.click()} disabled={busy}>{busy ? "Uploading…" : "Choose files"}</button>
        <input ref={input} type="file" multiple hidden accept=".pdf,.docx,.pptx,.txt,.md" onChange={(e) => upload(e.target.files)} />
      </div>
      <Err msg={err || list.error} />
      <div className="card">
        <h3>Sources</h3>
        <table><thead><tr><th>Title</th><th>Type</th><th>Status</th><th>Passages</th><th /></tr></thead><tbody>
          {list.data?.map((s) => (
            <tr key={s.id}>
              <td><b>{s.title}</b><br /><small className="muted">{s.authors} {s.year ?? ""} {s.url && <a href={s.url} target="_blank" rel="noreferrer">link</a>}</small></td>
              <td>{s.kind === "upload" ? s.filename.split(".").pop()?.toUpperCase() : `${s.resource_type} ${s.verified ? "· verified" : ""}`}</td>
              <td><Badge tone={s.kind === "external" ? (s.approval === "approved" ? "green" : s.approval === "rejected" ? "red" : "amber") : tone(s.status)}>{s.kind === "external" ? s.approval : s.status}</Badge>{s.error && <div className="err small">{s.error}</div>}</td>
              <td>{s.chunk_count || "—"}</td>
              <td className="right">
                {s.approval === "pending" && <><button className="mini" onClick={async () => { await api.patch(`/api/materials/${s.id}/approve`, {}); list.reload(); }}>Approve</button> <button className="mini ghost" onClick={async () => { await api.patch(`/api/materials/${s.id}/reject`, {}); list.reload(); }}>Reject</button></>}
                {s.kind === "upload" && <button className="mini ghost" onClick={async () => { await api.patch(`/api/materials/${s.id}/${s.approval === "approved" ? "reject" : "approve"}`, {}); list.reload(); }}>{s.approval === "approved" ? "Exclude" : "Include"}</button>}
                {" "}<button className="mini danger" onClick={async () => { if (confirm(`Delete “${s.title}” and its index?`)) { await api.del(`/api/materials/${s.id}`); list.reload(); } }}>Delete</button>
              </td>
            </tr>
          ))}
          {!list.data?.length && <tr><td colSpan={5} className="muted">No material yet.</td></tr>}
        </tbody></table>
      </div>
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); setErr(""); try { await api.post(`/api/courses/${course.id}/resources`, res); setRes({ ...res, title: "", identifier: "" }); list.reload(); } catch (x: J) { setErr(x.message); } }}>
        <h3>Add a verified reference</h3>
        <p className="muted small">Checked against Open Library, Crossref, YouTube oEmbed or a live HEAD request before it is added. Existence is verified — relevance is your call.</p>
        <div className="row">
          <label>Type<select value={res.type} onChange={(e) => setRes({ ...res, type: e.target.value })}><option value="book">Book (ISBN / title)</option><option value="paper">Paper (DOI)</option><option value="video">YouTube video (URL)</option><option value="web">Web page (URL)</option></select></label>
          <label className="grow">Identifier<input value={res.identifier} onChange={(e) => setRes({ ...res, identifier: e.target.value })} placeholder="ISBN, DOI or URL" /></label>
          <label className="grow">Title (books, optional)<input value={res.title} onChange={(e) => setRes({ ...res, title: e.target.value })} /></label>
          <button type="submit">Verify &amp; add</button>
        </div>
      </form>
    </div>
  );
}
