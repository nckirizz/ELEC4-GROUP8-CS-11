"""Import: the other half of "Download Excel" (services/importer.py and the two import endpoints)."""
import io
import sqlite3
import unittest
from datetime import date, datetime
from unittest import mock

from openpyxl import Workbook, load_workbook

from pipeline.acquire import AcquireStage
from pipeline.exceptions import DataSourceError
from services import importer
from tests.test_edit_delete import GOOD, VIOLATION, Base


def xlsx_bytes(rows):
    """A tiny workbook: a title line, an empty line, then the given rows."""
    wb = Workbook()
    ws = wb.active
    ws.append(["EcoTrack — Collections"])
    ws.append([])
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def post_file(client, url, data, name):
    return client.post(url, data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


class TestReadRows(unittest.TestCase):
    cols, need = importer.COLLECTION_COLUMNS, importer.COLLECTION_REQUIRED

    def test_header_under_a_title_and_total_row_is_skipped(self):
        data = xlsx_bytes([["Date", "Barangay", "Purok", "Waste type", "Weight"],
                           [datetime(2026, 11, 2), "Poblacion", "Purok 1", "Recyclable", 45.0],
                           [date(2026, 11, 3), "Poblacion", "Purok 1", "Residual", 12.5],
                           [None, None, None, None, None],
                           ["Total", None, None, None, 57.5]])
        rows = importer.read_rows("a.xlsx", data, self.cols, self.need)
        self.assertEqual([(r["date"], r["weight_kg"], r["_row"]) for r in rows],
                         [("2026-11-02", "45", 4), ("2026-11-03", "12.5", 5)])
        self.assertEqual(rows[0]["collector"], "")                 # optional column, filled in empty

    def test_csv_with_other_column_names(self):
        text = "﻿collected_on,BARANGAY,purok,waste_type,weight (kg)\n2026-11-02,Poblacion,Purok 1,recyclable,45\n"
        rows = importer.read_rows("a.CSV", text.encode(), self.cols, self.need)
        self.assertEqual(rows[0]["weight_kg"], "45")
        self.assertEqual(rows[0]["_row"], 2)

    def test_files_that_cannot_be_imported(self):
        cases = [("a.txt", b"x", "choose an Excel"), ("a.xlsx", b"", "empty"),
                 ("a.xlsx", b"not a zip", "could not be opened"), ("a.csv", b"\xff\xfe\x00", "UTF-8"),
                 ("a.csv", b"name,age\nAna,3\n", "header row"), ("a.csv", b"Date,Barangay,Purok,Type,Weight\n", "no data rows"),
                 ("a.csv", b"x" * (importer.MAX_BYTES + 1), "too big")]
        for name, data, words in cases:
            with self.assertRaises(importer.ImportFileError, msg=name) as ctx:
                importer.read_rows(name, data, self.cols, self.need)
            self.assertIn(words, str(ctx.exception))

    def test_too_many_rows(self):
        text = "Date,Barangay,Purok,Type,Weight\n" + "2026-11-02,Poblacion,Purok 1,residual,1\n" * 4
        with mock.patch.object(importer, "MAX_ROWS", 3), self.assertRaises(importer.ImportFileError):
            importer.read_rows("a.csv", text.encode(), self.cols, self.need)

    def test_cell_text(self):
        self.assertEqual(importer._cell_text(12.0), "12")
        self.assertEqual(importer._cell_text(None), "")
        self.assertEqual(importer._cell_text(datetime(2026, 1, 2, 9, 30)), "2026-01-02")


class TestAcquireFromRows(unittest.TestCase):
    """AcquireStage can start from rows already read (an inherited stage, one more source)."""
    def test_rows_are_copied_and_checked(self):
        row = {"date": "2026-11-02", "barangay": "A", "purok": "B", "waste_type": "residual", "weight_kg": "1", "_row": 4}
        out, rejected = AcquireStage(rows=[row]).process([])
        self.assertEqual((out, rejected), ([row], []))
        self.assertIsNot(out[0], row)
        with self.assertRaises(DataSourceError):
            AcquireStage(rows=[]).process([])
        with self.assertRaises(DataSourceError):
            AcquireStage(rows=[{"date": "x"}]).process([])
        with self.assertRaises(DataSourceError):
            AcquireStage(rows=[row] * 3, max_rows=2).process([])


class TestImportCollections(Base):
    URL = "/api/collections/import"

    def test_only_officers_may_import(self):
        data = b"Date,Barangay,Purok,Waste type,Weight\n2026-11-02,Poblacion,Purok 1,recyclable,45\n"
        self.assertEqual(post_file(self.client, self.URL, data, "a.csv").status_code, 401)
        for role in ("collector", "enro"):
            self.login(role)
            self.assertEqual(post_file(self.client, self.URL, data, "a.csv").status_code, 403)

    def test_export_then_import_round_trip(self):
        self.login("officer")
        self.client.post("/api/collections", json=GOOD)
        exported = self.client.get("/api/collections.xlsx").data
        res = post_file(self.client, self.URL, exported, "EcoTrack-collections.xlsx")
        body = res.get_json()
        self.assertEqual(res.status_code, 200)
        self.assertEqual((body["rows"], body["saved"], body["already_saved"]), (1, 0, 1))      # nothing new
        self.assertEqual(body["rejected"], [])                                  # duplicates are counted, not listed

        wb = load_workbook(io.BytesIO(exported))
        ws = wb.active
        ws["A6"] = "2026-11-20"                                                # change the date: a new record
        ws.append(["2026-11-21", "Poblacion", "Purok 1", "plastic", 3])         # a bad waste type
        ws.append(["2026-11-22", "Nowhere", "Purok 1", "residual", 3])          # an unknown barangay
        out = io.BytesIO()
        wb.save(out)
        body = post_file(self.client, self.URL, out.getvalue(), "edited.xlsx").get_json()
        self.assertEqual((body["saved"], body["already_saved"]), (1, 0))
        reasons = sorted(r["reason"] for r in body["rejected"])
        self.assertEqual(len(reasons), 2)
        self.assertTrue(any("waste type" in r for r in reasons))
        self.assertTrue(any("unknown purok" in r for r in reasons))
        dates = [r["collected_on"] for r in self.client.get("/api/collections").get_json()]
        self.assertIn("2026-11-20", dates)

    def test_import_is_logged_as_a_pipeline_run(self):
        self.login("officer")
        data = b"Date,Barangay,Purok,Waste type,Weight\n2026-11-02,Poblacion,Purok 1,recyclable,45\n"
        post_file(self.client, self.URL, data, "mine.csv")
        runs = self.client.get("/api/pipeline/runs").get_json()
        self.assertEqual(runs[0]["source"], "import: mine.csv")

    def test_bad_file_gets_a_clear_400(self):
        self.login("officer")
        res = post_file(self.client, self.URL, b"hello", "notes.txt")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Excel", res.get_json()["error"])
        res = self.client.post(self.URL, data={}, content_type="multipart/form-data")
        self.assertEqual(res.status_code, 400)


class TestImportViolations(Base):
    URL = "/api/violations/import"

    def test_rows_are_checked_like_the_form(self):
        self.login("officer")
        text = ("Date,Barangay,Purok,Violation,Notes,Status\n"
                "2026-11-03,poblacion,purok 1,Mixed waste,Plastic in the wet bin,Resolved\n"
                "2026-11-04,Poblacion,Purok 1,Burning,,Open\n"
                "2026-11-04,Poblacion,Purok 1,Burning,,maybe\n"
                "2099-01-01,Poblacion,Purok 1,Burning,,\n"
                "2026-11-04,Nowhere,Purok 1,Burning,,\n")
        body = post_file(self.client, self.URL, text.encode(), "v.csv").get_json()
        self.assertEqual((body["rows"], body["saved"], body["rejected_total"]), (5, 2, 3))
        self.assertEqual([r["row"] for r in body["rejected"]], [4, 5, 6])
        rows = self.client.get("/api/violations").get_json()
        resolved = {r["violation_type"]: r["resolved"] for r in rows}
        self.assertEqual(resolved, {"Mixed waste": 1, "Burning": 0})

    def test_export_then_import_skips_what_is_saved(self):
        self.login("officer")
        self.client.post("/api/violations", json=VIOLATION)
        exported = self.client.get("/api/violations.xlsx").data
        body = post_file(self.client, self.URL, exported, "v.xlsx").get_json()
        self.assertEqual((body["saved"], body["already_saved"], body["rejected"]), (0, 1, []))

    def test_only_officers(self):
        self.login("collector")
        self.assertEqual(post_file(self.client, self.URL, b"x", "v.csv").status_code, 403)


class TestFormStillUsesTheSameChecks(Base):
    def test_violation_form_answers_unchanged(self):
        self.login("officer")
        res = self.client.post("/api/violations", json=VIOLATION)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(set(res.get_json()), {"id", "recorded_on", "barangay", "purok", "violation_type", "description"})
        self.assertEqual(self.client.post("/api/violations", json={**VIOLATION, "recorded_on": "2099-01-01"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
