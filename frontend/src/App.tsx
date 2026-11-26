import { useEffect, useState } from "react";
import { api, J, token } from "./api";
import { Err, useAsync } from "./ui";
import Materials from "./tabs/Materials";
import Lectures from "./tabs/Lectures";
import Assessments from "./tabs/Assessments";
import Insights from "./tabs/Insights";
import Timeline from "./tabs/Timeline";
import Schedule from "./tabs/Schedule";
import Chat from "./tabs/Chat";

function Login({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("prof@demo.edu");
  const [password, setPassword] = useState("demo1234");
  const [mode, setMode] = useState<"login" | "register">("login");
  const [err, setErr] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const r = await api.post(`/api/auth/${mode}`, { email, password, name: email.split("@")[0] });
      token.set(r.token); onDone();
    } catch (x: J) { setErr(x.message); }
  };
  return (
    <div className="login-wrap">
      <form className="card login" onSubmit={submit}>
        <div className="logo big">C</div>
        <h1>CoProfessor</h1>
        <p className="muted">AI co-professor for lecture planning, assessment and course management.</p>
        <label>Email<input value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" /></label>
        <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /></label>
        <Err msg={err} />
        <button type="submit">{mode === "login" ? "Sign in" : "Create account"}</button>
        <button type="button" className="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>{mode === "login" ? "New here? Create an account" : "Have an account? Sign in"}</button>
        <p className="hint">Demo account is pre-filled: prof@demo.edu / demo1234</p>
      </form>
    </div>
  );
}

const TABS = ["Materials", "Lectures", "Assessments", "Insights", "Timeline", "Schedule"] as const;
type Tab = (typeof TABS)[number];

function NewCourse({ onDone }: { onDone: (c: J) => void }) {
  const [f, setF] = useState({ title: "", code: "", student_level: "", objectives: "", lecture_minutes: 60 });
  const [err, setErr] = useState("");
  return (
    <form className="card stack" onSubmit={async (e) => { e.preventDefault(); try { onDone(await api.post("/api/courses", f)); } catch (x: J) { setErr(x.message); } }}>
      <h3>New course</h3>
      <label>Title<input required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Computer Networks" /></label>
      <div className="row"><label>Code<input value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} placeholder="CS305" /></label>
        <label>Class length (min)<input type="number" min={5} max={300} value={f.lecture_minutes} onChange={(e) => setF({ ...f, lecture_minutes: +e.target.value })} /></label></div>
      <label>Student level<input value={f.student_level} onChange={(e) => setF({ ...f, student_level: e.target.value })} placeholder="3rd year B.Tech" /></label>
      <label>Objectives<textarea value={f.objectives} onChange={(e) => setF({ ...f, objectives: e.target.value })} placeholder="What should students be able to do?" /></label>
      <Err msg={err} /><button type="submit">Create course</button>
    </form>
  );
}

export default function App() {
  const [authed, setAuthed] = useState(!!token.get());
  if (!authed) return <Login onDone={() => setAuthed(true)} />;
  return <Shell onLogout={() => { token.clear(); setAuthed(false); }} />;
}

function Shell({ onLogout }: { onLogout: () => void }) {
  const courses = useAsync<J[]>(() => api.get("/api/courses"), []);
  const health = useAsync<J>(() => api.get("/api/health"), []);
  const [cid, setCid] = useState<number | null>(null);
  const [tab, setTab] = useState<Tab>("Lectures");
  const [creating, setCreating] = useState(false);
  const [focusLecture, setFocusLecture] = useState<number | null>(null);
  const [rev, setRev] = useState(0);  // bumps when chat changes data so panels refresh
  useEffect(() => { if (cid === null && courses.data?.length) setCid(courses.data[0].id); }, [courses.data, cid]);
  const course = courses.data?.find((c) => c.id === cid);

  return (
    <div className="shell">
      <aside className="rail">
        <div className="brand"><div className="logo">C</div><div><b>CoProfessor</b><small>AI teaching assistant</small></div></div>
        <div className="rail-h">Courses</div>
        {courses.data?.map((c) => (
          <button key={c.id} className={`course-btn ${c.id === cid ? "on" : ""}`} onClick={() => { setCid(c.id); setCreating(false); setFocusLecture(null); }}>
            <b>{c.title}</b><small>{c.code} · {c.counts.lectures} lectures · {c.counts.sources} sources</small>
          </button>
        ))}
        <button className="course-btn add" onClick={() => setCreating(true)}>＋ New course</button>
        <div className="grow" />
        {health.data?.offline_engine && <div className="engine" title="Set LLM_PROVIDER=gemini|openai|anthropic in .env for generative output">Offline extractive engine — no API key needed. Switch to a hosted model in .env for generative quality.</div>}
        <button className="ghost light" onClick={onLogout}>Sign out</button>
      </aside>

      <main className="main">
        {creating ? <NewCourse onDone={(c) => { courses.reload(); setCid(c.id); setCreating(false); }} /> : !course ? <div className="empty">Create a course to begin.</div> : (
          <>
            <header className="head">
              <div><h1>{course.title} <small>{course.code}</small></h1><p className="muted">{course.student_level || "Level not set"} · {course.lecture_minutes} min classes</p></div>
              <nav className="tabs" role="tablist">{TABS.map((t) => <button key={t} role="tab" aria-selected={t === tab} className={t === tab ? "on" : ""} onClick={() => setTab(t)}>{t}</button>)}</nav>
            </header>
            <section className="pane" key={`${course.id}-${tab}-${rev}`}>
              {tab === "Materials" && <Materials course={course} />}
              {tab === "Lectures" && <Lectures course={course} focus={focusLecture} setFocus={setFocusLecture} />}
              {tab === "Assessments" && <Assessments course={course} />}
              {tab === "Insights" && <Insights course={course} />}
              {tab === "Timeline" && <Timeline course={course} />}
              {tab === "Schedule" && <Schedule course={course} onSaved={courses.reload} />}
            </section>
          </>
        )}
      </main>
      {course && !creating && <Chat course={course} lectureId={focusLecture} onChanged={() => { setRev((r) => r + 1); courses.reload(); }} />}
    </div>
  );
}
