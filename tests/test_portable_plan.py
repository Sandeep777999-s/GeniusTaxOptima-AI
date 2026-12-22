"""Simulate Vercel sending requests to servers with separate /tmp files."""
import tempfile
import unittest
from pathlib import Path
from app import create_app


class WorkerSwitchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workers = [Path(tmp.name)/f"{i}.db" for i in range(3)]
        for path in self.workers:
            self.app = create_app(dict(TESTING=True, IS_VERCEL=True, SECRET_KEY="unit-tests-only",
                                       DATABASE_PATH=path, SESSION_COOKIE_SECURE=False))
        self.c = self.app.test_client()

    def post(self, path, **data):
        with self.c.session_transaction() as s:
            data["csrf_token"] = s["csrf_token"]
        return self.c.post(path, data=data)

    def register(self, name):
        self.c.get("/auth/register")
        self.post("/auth/register", full_name=name, email=name+"@example.com",
                  password="test-only", confirm_password="test-only")
        self.c.get("/calculator")

    def calculate(self):
        response = self.post("/calculator", basic_salary="1500000", financial_year="2026-27",
                             label="Fictional plan")
        self.assertEqual(response.status_code,302)
        self.assertTrue(response.location.startswith("/results/"),response.location)
        self.assertLess(len(response.headers["Set-Cookie"]),4093)
        return response.location

    def test_separate_workers_and_reused_local_ids(self):
        original=self.c
        self.app.config["DATABASE_PATH"]=self.workers[0]
        self.register("First")
        self.app.config["DATABASE_PATH"]=self.workers[1]
        self.c=self.app.test_client()
        self.register("Second")
        second=self.calculate()
        self.c=original
        self.assertNotIn(b"Fictional plan",self.c.get("/history").data)
        self.assertEqual(self.c.get(second).status_code,302)
        first=self.calculate()
        for path in self.workers:
            self.app.config["DATABASE_PATH"]=path
            result=self.c.get(first)
            self.assertEqual(result.status_code,200)
            self.assertIn(b"Fictional plan", result.data)
            self.assertIn(b"Fictional plan",self.c.get("/history").data)
            pdf=self.c.get(first.replace("/results/","/reports/")+"/pdf")
            self.assertTrue(pdf.data.startswith(b"%PDF"))
        self.post("/auth/logout")
        self.assertEqual(self.c.get(first).status_code,302)

    def test_guest_can_edit_and_delete(self):
        self.c.get("/auth/login")
        self.post("/auth/demo")
        self.c.get("/calculator")
        path=self.calculate()
        cid=path.split("/")[-1]
        self.assertIn(b"Fictional plan", self.c.get("/calculator?from_id="+cid).data)
        self.post("/history/"+cid+"/delete")
        self.assertNotIn(b"Fictional plan",self.c.get("/history").data)
