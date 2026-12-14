import gc
import io
import os
import tempfile
import unittest
import warnings

from app import create_app
from auth import add_user
from pipeline.acquire import AcquireStage, MAX_ROWS
from pipeline.exceptions import DataSourceError

HEADER = "date,barangay,purok,waste_type,weight_kg,collector\n"
GOOD_ROW = "2026-11-02,Poblacion,Purok 1,recyclable,45,A\n"


def upload(client, text, name="notebook.csv"):
    data = {"file": (io.BytesIO(text.encode("utf-8")), name)}
    return client.post("/api/pipeline/upload", data=data, content_type="multipart/form-data")


class TestUpload(unittest.TestCase):
    def setUp(self):
        db = os.path.join(tempfile.mkdtemp(), "t.db")
        self.app = create_app(db, seed=False)
        for role in ("officer", "collector", "enro"):
            add_user(db, role, role.title(), role, "pw-" + role)
        self.client = self.app.test_client()
        self.login("officer")

    def login(self, role):
        self.client.post("/api/login", json={"username": role, "password": "pw-" + role})

    def test_valid_file_runs_all_five_stages_and_saves(self):
        res = upload(self.client, HEADER + GOOD_ROW)
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual([s["stage"] for s in body["stages"]],
                         ["acquire", "validate", "clean", "store", "process"])
        self.assertEqual((body["saved"], body["rejected_total"]), (1, 0))
        rows = self.client.get("/api/collections").get_json()
        self.assertEqual(len(rows), 1)

    def test_bad_rows_are_rejected_with_reasons_and_row_numbers(self):
        text = HEADER + GOOD_ROW + "2026-11-03,Poblacion,Purok 1,glass,5,A\n2026-11-03,Pangapisan North,Purok 1,recyclable,-1,A\n"
        body = upload(self.client, text).get_json()
        self.assertEqual(body["saved"], 1)
        self.assertEqual(body["rejected_total"], 2)
        reasons = {(r["row"], r["stage"]) for r in body["rejected"]}
        self.assertEqual(reasons, {(3, "validate"), (4, "validate")})

    def test_same_file_twice_is_not_stored_twice(self):
        upload(self.client, HEADER + GOOD_ROW)
        body = upload(self.client, HEADER + GOOD_ROW).get_json()
        self.assertEqual(body["saved"], 0)
        self.assertEqual(body["rejected"][0]["reason"], "already stored")
        self.assertEqual(len(self.client.get("/api/collections").get_json()), 1)

    def test_missing_column_is_400_and_logged_as_failed(self):
        res = upload(self.client, "date,barangay,weight_kg\n2026-11-02,Poblacion,5\n")
        self.assertEqual(res.status_code, 400)
        self.assertIn("waste_type", res.get_json()["error"])
        runs = self.client.get("/api/pipeline/runs").get_json()
        self.assertEqual(runs[0]["stages"][0]["status"], "failed")

    def test_empty_file_too_many_rows_and_wrong_type(self):
        self.assertEqual(upload(self.client, "").status_code, 400)
        big = HEADER + GOOD_ROW * (MAX_ROWS + 1)
        res = upload(self.client, big)
        self.assertEqual(res.status_code, 400)
        self.assertIn("too many rows", res.get_json()["error"])
        self.assertEqual(upload(self.client, HEADER, "notes.txt").status_code, 400)

    def test_no_file_and_non_utf8_are_400(self):
        self.assertEqual(self.client.post("/api/pipeline/upload", data={},
                         content_type="multipart/form-data").status_code, 400)
        data = {"file": (io.BytesIO(b"\xff\xfe\x00bad"), "x.csv")}
        res = self.client.post("/api/pipeline/upload", data=data, content_type="multipart/form-data")
        self.assertEqual(res.status_code, 400)

    def test_oversized_upload_is_413_json(self):
        data = {"file": (io.BytesIO(b"a" * (1024 * 1024 + 10)), "big.csv")}
        # The refused body sits in a temporary file inside Werkzeug's test client, which it never
        # closes when the app stops at 413. Collect it here so its warning does not clutter the output.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            res = self.client.post("/api/pipeline/upload", data=data, content_type="multipart/form-data")
            gc.collect()
        self.assertEqual(res.status_code, 413)
        self.assertIn("too large", res.get_json()["error"])

    def test_header_case_bom_and_extra_columns_are_tolerated(self):
        text = "\ufeffDate, Barangay ,Purok,WASTE_TYPE,weight_kg,notes\n2026-11-02,Poblacion,Purok 1,recyclable,45,hello\n"
        body = upload(self.client, text).get_json()
        self.assertEqual(body["saved"], 1)

    def test_run_history_and_reject_details(self):
        body = upload(self.client, HEADER + GOOD_ROW + "2026-11-03,,Purok 1,recyclable,5,A\n").get_json()
        runs = self.client.get("/api/pipeline/runs").get_json()
        self.assertEqual(runs[0]["run_id"], body["run_id"])
        self.assertEqual(runs[0]["source"], "notebook.csv")
        self.assertEqual(len(runs[0]["stages"]), 5)
        rejects = self.client.get(f"/api/pipeline/runs/{body['run_id']}/rejects").get_json()
        self.assertEqual(len(rejects), 1)
        self.assertIn("barangay", rejects[0]["reason"])
        self.assertEqual(self.client.get("/api/pipeline/runs/not-an-id/rejects").status_code, 400)

    def test_permissions(self):
        anon = self.app.test_client()
        self.assertEqual(upload(anon, HEADER).status_code, 401)
        self.client.post("/api/logout")
        self.login("collector")                                   # collectors log on their own puroks only
        self.assertEqual(upload(self.client, HEADER + GOOD_ROW).status_code, 403)
        self.assertEqual(self.client.get("/pipeline").status_code, 302)
        self.client.post("/api/logout")
        self.login("enro")
        self.assertEqual(upload(self.client, HEADER + GOOD_ROW).status_code, 403)
        self.assertEqual(self.client.get("/api/pipeline/runs").status_code, 200)

    def test_pipeline_page_needs_login(self):
        self.assertEqual(self.app.test_client().get("/pipeline").status_code, 302)
        res = self.client.get("/pipeline")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Data pipeline", res.data)


class TestAcquireStream(unittest.TestCase):
    def test_stream_input_and_row_numbers(self):
        stage = AcquireStage(stream=io.StringIO(HEADER + GOOD_ROW + GOOD_ROW, newline=""))
        rows, _ = stage.process([])
        self.assertEqual([r["_row"] for r in rows], [2, 3])

    def test_short_rows_become_empty_strings(self):
        rows, _ = AcquireStage(stream=io.StringIO(HEADER + "2026-11-02,Poblacion\n")).process([])
        self.assertEqual(rows[0]["weight_kg"], "")

    def test_missing_file_still_raises(self):
        with self.assertRaises(DataSourceError):
            AcquireStage("nope.csv").process([])


if __name__ == "__main__":
    unittest.main()
