"""End-to-end API scenarios across all five phases."""
from datetime import date, timedelta

from tests.conftest import make_user


def lecture(client, auth, cid, topic="Deadlocks", **kw):
    r = client.post(f"/api/courses/{cid}/lectures", headers=auth, json={"topic": topic, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_auth_required_and_tenant_isolation(client, os_course, auth):
    assert client.get("/api/courses").status_code == 401
    other = make_user(client)
    assert client.get(f"/api/courses/{os_course['id']}", headers=other).status_code == 404
    assert client.get(f"/api/courses/{os_course['id']}", headers=auth).status_code == 200


def test_upload_validation(client, auth, os_course):
    cid = os_course["id"]
    assert client.post(f"/api/courses/{cid}/materials", headers=auth, files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 415
    assert client.post(f"/api/courses/{cid}/materials", headers=auth, files={"file": ("x.pdf", b"not a pdf", "application/pdf")}).status_code == 422
    assert client.post(f"/api/courses/{cid}/materials", headers=auth, files={"file": ("x.pdf", b"", "application/pdf")}).status_code == 422
    srcs = client.get(f"/api/courses/{cid}/materials", headers=auth).json()
    assert srcs[0]["status"] == "indexed" and srcs[0]["chunk_count"] > 5


def test_duplicate_upload_rejected(client, auth, os_course, syn):
    with open(syn / "os" / "textbook.pdf", "rb") as f:
        r = client.post(f"/api/courses/{os_course['id']}/materials", headers=auth, files={"file": ("again.pdf", f, "application/pdf")})
    assert r.status_code == 409


def test_phase1_plan_fits_time_is_grounded_and_versioned(client, auth, os_course):
    l = lecture(client, auth, os_course["id"], duration_min=50)
    plan = client.post(f"/api/lectures/{l['id']}/plan/generate", headers=auth).json()
    c = plan["content"]
    assert c["total_min"] == 50 == sum(s["minutes"] for s in c["segments"])
    grounded = [s for s in c["segments"] if s.get("grounded")]
    assert grounded and all(cid in {int(k) for k in plan["citations"]} for s in grounded for cid in s["grounding"])
    assert all("p." in v["label"] for v in plan["citations"].values())
    # professor edit: pin one segment, others rebalance, new version, still exactly 50
    e = client.patch(f"/api/lectures/{l['id']}/plan", headers=auth, json={"edits": [{"ordinal": 2, "minutes": 15}]}).json()
    assert e["version"] == 2 and e["content"]["total_min"] == 50 and e["content"]["segments"][1]["minutes"] == 15
    # drop a segment: renumbered, rebalanced
    d = client.patch(f"/api/lectures/{l['id']}/plan", headers=auth, json={"drop": [1]}).json()
    assert [s["ordinal"] for s in d["content"]["segments"]] == list(range(1, len(d["content"]["segments"]) + 1)) and d["content"]["total_min"] == 50
    # impossible pin refused, nothing written
    bad = client.patch(f"/api/lectures/{l['id']}/plan", headers=auth, json={"edits": [{"ordinal": 1, "minutes": 300}]})
    assert bad.status_code == 422
    assert len(client.get(f"/api/lectures/{l['id']}/plan/versions", headers=auth).json()) == 3
    # changing the class length re-fits the stored plan
    client.patch(f"/api/lectures/{l['id']}", headers=auth, json={"duration_min": 90})
    assert client.get(f"/api/lectures/{l['id']}/plan", headers=auth).json()["content"]["total_min"] == 90


def test_plan_without_material_asks_for_it(client, auth):
    c = client.post("/api/courses", headers=auth, json={"title": "Empty"}).json()
    l = lecture(client, auth, c["id"], topic="Quantum Gravity")
    p = client.post(f"/api/lectures/{l['id']}/plan/generate", headers=auth).json()["content"]
    assert p["clarifications"] and all(not s.get("grounded") for s in p["segments"])


def test_teaching_support_and_trail(client, auth, os_course):
    l = lecture(client, auth, os_course["id"], topic="Virtual Memory and Paging")
    s = client.post(f"/api/lectures/{l['id']}/teaching-support/generate", headers=auth).json()["content"]
    assert s["industry_applications"] and s["activities"] and s["alternative_explanations"]
    assert {a["format"] for a in s["activities"]} <= {"pair", "group", "demo", "poll", "debate", "think-pair-share"}
    t = client.post(f"/api/lectures/{l['id']}/trail/generate", headers=auth).json()["content"]
    assert t["pre_class_teasers"] and t["practice"] and t["post_class_summary"]


def test_assessment_lifecycle_and_analytics(client, auth, os_course):
    cid = os_course["id"]
    a = client.post(f"/api/courses/{cid}/assessments", headers=auth, json={"topics": ["Deadlocks", "CPU Scheduling"], "mcq": 4, "short": 2, "long": 1}).json()
    assert a["status"] == "draft" and a["total_marks"] > 0
    assert client.post(f"/api/assessments/{a['id']}/submissions", headers=auth, json={"student_ref": "s1", "answers": {}}).status_code == 409
    assert "answer" not in client.get(f"/api/assessments/{a['id']}/student-view", headers=auth).json()["items"][0]
    client.patch(f"/api/assessments/{a['id']}", headers=auth, json={"status": "approved"})
    items = a["items"]
    perfect = {str(i["id"]): i["answer"] for i in items}
    blank = {str(i["id"]): "" for i in items}
    hi = client.post(f"/api/assessments/{a['id']}/submissions", headers=auth, json={"student_ref": "good", "answers": perfect}).json()
    lo = client.post(f"/api/assessments/{a['id']}/submissions", headers=auth, json={"student_ref": "none", "answers": blank}).json()
    assert hi["score"] > 0.8 * hi["max_score"] and lo["score"] == 0
    first = next(k for k, v in hi["result"].items() if v["type"] != "mcq")
    o = client.patch(f"/api/submissions/{hi['id']}", headers=auth, json={"item_id": first, "score": 0.5}).json()
    assert o["result"][first]["reviewed"] and o["score"] < hi["score"]
    client.post(f"/api/courses/{cid}/feedback", headers=auth, json={"rating": 2, "comment": "Too fast and confusing"})
    an = client.get(f"/api/courses/{cid}/analytics", headers=auth).json()
    assert an["n_students"] == 2 and an["topics"] and an["themes"]
    ins = client.post(f"/api/courses/{cid}/analytics/insights", headers=auth).json()
    assert ins["narrative"]["summary"] and ins["narrative"]["suggestions"]


def test_timeline_adds_prep_tasks_and_reminders(client, auth, os_course):
    cid = os_course["id"]
    due = (date.today() + timedelta(days=15)).isoformat()
    t = client.post(f"/api/courses/{cid}/tasks", headers=auth, json={"title": "Midterm", "kind": "exam", "due_date": due}).json()
    tasks = client.get(f"/api/courses/{cid}/tasks", headers=auth).json()
    prep = [x for x in tasks if x["parent_id"] == t["id"]]
    assert len(prep) >= 2 and all(x["auto"] and x["due_date"] < due for x in prep)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    client.post(f"/api/courses/{cid}/tasks", headers=auth, json={"title": "Late thing", "due_date": yesterday})
    r = client.get(f"/api/courses/{cid}/reminders", headers=auth).json()
    assert any(x["title"] == "Late thing" for x in r["overdue"])


def test_chat_actions_validated_and_schedule_preview_then_apply(client, auth, os_course):
    cid = os_course["id"]
    client.patch(f"/api/courses/{cid}", headers=auth, json={"start_date": "2027-01-04", "end_date": "2027-04-30", "class_weekdays": [0, 2]})
    ls = [lecture(client, auth, cid, topic=t) for t in ("Processes and Threads", "CPU Scheduling", "Deadlocks")]
    chat = lambda m, lid=None: client.post(f"/api/courses/{cid}/chat", headers=auth, json={"message": m, "lecture_id": lid}).json()
    # grounded Q&A with a citation resolved from the database
    r = chat("What is a deadlock?")
    assert r["citations"] and "p." in r["citations"][0]["label"]
    # ambiguous instruction -> clarification, nothing changed
    r = chat("generate a plan")
    assert r["action"] == "none" and r["clarification"]
    # instruction executes through the same service as the REST API
    r = chat("generate a plan for lecture 2")
    assert r["action"] == "generate_plan" and client.get(f"/api/lectures/{ls[1]['id']}/plan", headers=auth).status_code == 200
    r = chat("make this 75 minutes", ls[1]["id"])
    assert client.get(f"/api/lectures/{ls[1]['id']}/plan", headers=auth).json()["content"]["total_min"] == 75
    # schedule: preview first, nothing written; then apply
    before = [l["scheduled_date"] for l in client.get(f"/api/courses/{cid}/lectures", headers=auth).json()]
    r = chat("there is a holiday on 2027-01-06")
    assert r["action"] == "recalibrate" and r["result"]["applied"] is False
    assert [l["scheduled_date"] for l in client.get(f"/api/courses/{cid}/lectures", headers=auth).json()] == before
    r = chat("apply")
    assert r["result"]["applied"] is True
    after = [l["scheduled_date"] for l in client.get(f"/api/courses/{cid}/lectures", headers=auth).json()]
    assert after != before and "2027-01-06" not in after
    # nothing pending now -> refuses to apply blindly
    assert chat("apply")["result"]["type"] == "none"
    # unknown lecture is refused, not half-applied
    assert "no lecture 99" in chat("generate a plan for lecture 99")["reply"].lower()


def test_health_ready_metrics(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/ready").json()["ready"] is True
    assert b"coprof_http_requests_total" in client.get("/metrics").content
