"""End-to-end integration tests for Automated IAM & Zero-Touch User Lifecycle Portal."""

import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request


class TestIamPortalE2E(unittest.TestCase):
    """Test the full IAM portal lifecycle against a live Uvicorn server."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls._tmp_dir.name) / "e2e_portal.db"
        cls.port = 8015
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        env = os.environ.copy()
        env["DATABASE_PATH"] = str(cls.db_path)
        env["DRY_RUN"] = "True"
        env["GEMINI_API_KEY"] = "your_gemini_api_key_here"

        cls.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(cls.port),
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        for _ in range(30):
            time.sleep(0.4)
            try:
                with urllib.request.urlopen(f"{cls.base_url}/api/health", timeout=2) as resp:
                    if resp.status == 200:
                        return
            except Exception:
                continue
        raise RuntimeError("Uvicorn server failed to start for E2E tests.")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls._tmp_dir.cleanup()

    def request_json(
        self,
        path: str,
        method: str = "GET",
        payload: dict[str, object] | None = None,
    ) -> tuple[int, dict[str, object] | list[object]]:
        data = None
        headers: dict[str, str] = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_01_web_portal_and_master_data(self) -> None:
        with urllib.request.urlopen(f"{self.base_url}/", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            html = resp.read().decode("utf-8")
            self.assertIn("Automated IAM &amp; Zero-Touch User Lifecycle Portal", html)
            self.assertIn("btn-export-audit-csv", html)
            self.assertIn("/api/audit-logs/export", html)

        node_bin = shutil.which("node")
        if node_bin:
            scripts = re.findall(r"<script>([\s\S]*?)</script>", Path("templates/index.html").read_text(encoding="utf-8"))
            self.assertEqual(len(scripts), 1)
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tmp_js:
                tmp_js.write(scripts[0])
                js_path = tmp_js.name
            try:
                chk = subprocess.run([node_bin, "--check", js_path], capture_output=True, text=True)
                self.assertEqual(chk.returncode, 0, chk.stderr)
            finally:
                os.remove(js_path)

        st, health = self.request_json("/api/health")
        self.assertEqual(st, 200)
        self.assertEqual(health["database"], "connected")

        st, depts = self.request_json("/api/departments")
        self.assertEqual(st, 200)
        self.assertEqual(len(depts), 4)

        st, roles = self.request_json("/api/roles")
        self.assertEqual(st, 200)
        self.assertEqual(len(roles), 12)

    def test_02_full_lifecycle_and_csv_export(self) -> None:
        # 1. Onboard Content Strategist (dept=4 Pemasaran, role=12 Content Strategist)
        st, onboard = self.request_json(
            "/api/employees/onboard",
            "POST",
            {
                "full_name": "Dewi Lestari",
                "department_id": 4,
                "role_id": 12,
                "actor": "HR_TEST",
            },
        )
        self.assertEqual(st, 201)
        emp = onboard["employee"]
        emp_id = emp["id"]
        self.assertEqual(emp["employee_code"], "EMP-0001")
        self.assertEqual(emp["username"], "dewi.lestari")
        self.assertEqual(emp["status"], "ACTIVE")
        self.assertIn("Dewi Lestari", emp["onboarding_guide"])
        self.assertIn("Content Strategist", emp["onboarding_guide"])
        self.assertEqual(onboard["os_execution"][0]["status"], "SIMULATED")

        # 2. Read AI onboarding guide via profile endpoint
        st, profile = self.request_json(f"/api/employees/{emp_id}")
        self.assertEqual(st, 200)
        self.assertEqual(profile["onboarding_guide"], emp["onboarding_guide"])

        # 3. High-risk cross-department access request -> Finance Manager (role=4, dept=2 Keuangan)
        st, req_high = self.request_json(
            "/api/access-requests",
            "POST",
            {
                "employee_id": emp_id,
                "requested_role_id": 4,
                "business_justification": "Diperlukan akses sementara untuk rekonsiliasi anggaran kampanye tahunan.",
            },
        )
        self.assertEqual(st, 201)
        self.assertTrue(req_high["is_cross_department"])
        self.assertEqual(req_high["status"], "PENDING")
        self.assertGreaterEqual(req_high["risk_score"], 80)
        self.assertEqual(req_high["risk_level"], "CRITICAL")
        self.assertIsNotNone(req_high["risk_warning"])

        # Duplicate pending request blocked cleanly (409)
        st_dup, dup_err = self.request_json(
            "/api/access-requests",
            "POST",
            {
                "employee_id": emp_id,
                "requested_role_id": 4,
                "business_justification": "Pengajuan duplikat untuk peran yang sama.",
            },
        )
        self.assertEqual(st_dup, 409)
        self.assertEqual(dup_err["error"], "HTTP_ERROR")

        # 4. Approve high-risk request -> triggers OS group provisioning
        st, review_ok = self.request_json(
            f"/api/access-requests/{req_high['id']}/review",
            "POST",
            {
                "decision": "APPROVED",
                "reviewed_by": "CFO_APPROVER",
                "review_notes": "Disetujui dengan pengawasan audit 7 hari.",
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(review_ok["access_request"]["status"], "APPROVED")
        self.assertEqual(review_ok["os_execution"][0]["action"], "provision")
        self.assertIn("iam-finance-admins", review_ok["os_execution"][0]["command_str"])

        # 5. Transfer employee to Keuangan / Financial Analyst (dept=2, role=5)
        st, transfer = self.request_json(
            f"/api/employees/{emp_id}/transfer",
            "PATCH",
            {
                "department_id": 2,
                "role_id": 5,
                "reason": "Mutasi resmi ke divisi Keuangan",
            },
        )
        self.assertEqual(st, 200)
        self.assertEqual(transfer["employee"]["department_name"], "Keuangan")
        self.assertEqual(transfer["employee"]["role_name"], "Financial Analyst")
        self.assertEqual([x["action"] for x in transfer["os_execution"]], ["deprovision", "provision"])

        # 6. Instant offboarding -> revokes primary iam-finance + approved iam-finance-admins
        st, offboard = self.request_json(
            f"/api/employees/{emp_id}/offboard",
            "POST",
            {"reason": "Resign efektif hari ini", "actor": "IT_SEC_ADMIN"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(offboard["employee"]["status"], "INACTIVE")
        self.assertIsNotNone(offboard["employee"]["offboarded_at"])
        self.assertIn("iam-finance,iam-finance-admins", offboard["os_execution"][0]["command_str"])

        # 7. Export all audit logs to CSV and validate rows
        with urllib.request.urlopen(f"{self.base_url}/api/audit-logs/export", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/csv", resp.headers.get("content-type", ""))
            disposition = resp.headers.get("content-disposition", "")
            self.assertIn("attachment; filename=", disposition)
            csv_text = resp.read().decode("utf-8-sig")

        rows = list(csv.DictReader(io.StringIO(csv_text)))
        actions = [r["Action"] for r in rows]
        self.assertEqual(
            actions,
            [
                "OFFBOARD",
                "TRANSFER",
                "ACCESS_REQUEST_APPROVED",
                "ACCESS_REQUEST_CREATED",
                "ONBOARD",
            ],
        )
        self.assertEqual(rows[0]["Employee Code"], "EMP-0001")
        self.assertEqual(rows[0]["Target Username"], "dewi.lestari")

        # Filtered CSV export
        with urllib.request.urlopen(
            f"{self.base_url}/api/audit-logs/export?action=OFFBOARD", timeout=5
        ) as resp:
            filtered_rows = list(csv.DictReader(io.StringIO(resp.read().decode("utf-8-sig"))))
        self.assertEqual(len(filtered_rows), 1)
        self.assertEqual(filtered_rows[0]["Action"], "OFFBOARD")

    def test_03_structured_error_responses(self) -> None:
        # 404 structured response
        st, err_404 = self.request_json("/api/employees/99999")
        self.assertEqual(st, 404)
        self.assertEqual(err_404["error"], "HTTP_ERROR")
        self.assertEqual(err_404["status_code"], 404)
        self.assertIn("detail", err_404)

        # 422 structured validation response
        st, err_422 = self.request_json(
            "/api/employees/onboard",
            "POST",
            {"full_name": " ", "department_id": 0, "role_id": 1},
        )
        self.assertEqual(st, 422)
        self.assertEqual(err_422["error"], "VALIDATION_ERROR")
        self.assertIn("fields", err_422)
        self.assertNotIn("Traceback", json.dumps(err_422))


if __name__ == "__main__":
    unittest.main(verbosity=2)
