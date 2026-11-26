"""Load test:  locust -f scripts/loadtest/locustfile.py --host http://localhost:8000   (needs the seeded demo)."""
import random

from locust import HttpUser, between, task

QUESTIONS = ["What is a deadlock?", "Explain thrashing", "What is a semaphore?", "How does round robin work?", "What is a page fault?"]


class Professor(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        r = self.client.post("/api/auth/login", json={"email": "prof@demo.edu", "password": "demo1234"})
        self.h = {"Authorization": "Bearer " + r.json()["token"]}
        self.cid = self.client.get("/api/courses", headers=self.h).json()[0]["id"]
        self.lectures = self.client.get(f"/api/courses/{self.cid}/lectures", headers=self.h).json()

    @task(6)
    def browse(self):
        l = random.choice(self.lectures)
        self.client.get(f"/api/lectures/{l['id']}/plan", headers=self.h, name="/api/lectures/:id/plan")

    @task(4)
    def ask(self):
        self.client.post(f"/api/courses/{self.cid}/chat", headers=self.h, json={"message": random.choice(QUESTIONS)}, name="chat (grounded Q&A)")

    @task(2)
    def analytics(self):
        self.client.get(f"/api/courses/{self.cid}/analytics", headers=self.h, name="analytics")

    @task(1)
    def generate_plan(self):
        l = random.choice(self.lectures)
        self.client.post(f"/api/lectures/{l['id']}/plan/generate", headers=self.h, name="plan generate")
