"""Read an uploaded Excel (.xlsx) or CSV file into rows for the Import buttons.

The same file that "Download Excel" gives you can be imported back: the title lines above the
table and the Total row under it are skipped. Column names are matched loosely ("Waste type",
"waste_type" and "Type" all work), so a hand-made sheet or a CSV works too.

read_rows(filename, data, columns) returns a list of dicts keyed by our field names, each with
"_row" = the row number in the file (shown next to each rejected row).
"""
import csv
import io
from datetime import date, datetime

from openpyxl import load_workbook

MAX_BYTES = 1024 * 1024              # 1 MB (the app refuses bigger uploads anyway)
MAX_ROWS = 2000
HEADER_SEARCH_ROWS = 20              # the header may sit under a title block


class ImportFileError(Exception):
    """The file cannot be imported at all (wrong type, unreadable, no header, too big)."""


# field name -> the column headings accepted for it (compared lower-case, without spaces/_ /())
COLLECTION_COLUMNS = {
    "date": ["date", "collected on", "collection date", "collected_on"],
    "barangay": ["barangay"],
    "purok": ["purok"],
    "waste_type": ["waste type", "waste_type", "type"],
    "weight_kg": ["weight", "weight kg", "weight (kg)", "weight_kg", "kg", "kilos"],
    "collector": ["collector"],
}
COLLECTION_REQUIRED = ("date", "barangay", "purok", "waste_type", "weight_kg")

VIOLATION_COLUMNS = {
    "recorded_on": ["date", "recorded on", "recorded_on"],
    "barangay": ["barangay"],
    "purok": ["purok"],
    "violation_type": ["violation", "violation type", "violation_type", "type"],
    "description": ["notes", "description", "note"],
    "status": ["status", "resolved"],
}
VIOLATION_REQUIRED = ("recorded_on", "barangay", "purok", "violation_type")


def _key(text):
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def _cell_text(value):
    """Turn one cell into text: dates as YYYY-MM-DD, 12.0 as 12, everything trimmed."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(round(value, 3))
    return str(value).strip()


def _grid_from_xlsx(data):
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:                       # openpyxl raises many kinds for a bad file
        raise ImportFileError("the Excel file could not be opened (is it a real .xlsx file?)") from exc
    try:
        sheet = book.worksheets[0]
        for values in sheet.iter_rows(values_only=True):
            yield [_cell_text(v) for v in values]
    finally:
        book.close()


def _grid_from_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportFileError("the CSV file must be UTF-8 text") from exc
    try:
        for values in csv.reader(io.StringIO(text, newline="")):
            yield [v.strip() for v in values]
    except csv.Error as exc:
        raise ImportFileError(f"not a readable CSV file: {exc}") from exc


def _find_header(cells, columns, required):
    """Map each field to its column index, or None when this row is not the header."""
    wanted = {field: {_key(name) for name in names} for field, names in columns.items()}
    found = {}
    for index, cell in enumerate(cells):
        k = _key(cell)
        for field, names in wanted.items():
            if field not in found and k in names:
                found[field] = index
                break
    return found if all(field in found for field in required) else None


def read_rows(filename, data, columns, required):
    """Read the first sheet (or the CSV) and return its data rows as dicts."""
    name = (filename or "").lower()
    if not data:
        raise ImportFileError("the file is empty")
    if len(data) > MAX_BYTES:
        raise ImportFileError("the file is too big (maximum 1 MB)")
    if name.endswith(".xlsx"):
        grid = _grid_from_xlsx(data)
    elif name.endswith(".csv"):
        grid = _grid_from_csv(data)
    else:
        raise ImportFileError("choose an Excel (.xlsx) or CSV (.csv) file")

    header, rows = None, []
    for row_no, cells in enumerate(grid, start=1):
        if header is None:
            if row_no > HEADER_SEARCH_ROWS:
                break
            header = _find_header(cells, columns, required)
            continue
        if not any(cells):
            continue                                            # blank line
        first = cells[header[required[0]]] if header[required[0]] < len(cells) else ""
        if first.lower() in ("total", "totals"):
            continue                                            # the Total row of our own export
        if len(rows) >= MAX_ROWS:
            raise ImportFileError(f"too many rows (maximum {MAX_ROWS})")
        row = {field: (cells[i] if i < len(cells) else "") for field, i in header.items()}
        for field in columns:
            row.setdefault(field, "")
        row["_row"] = row_no
        rows.append(row)

    if header is None:
        names = ", ".join(columns[f][0].title() for f in required)
        raise ImportFileError(f"could not find the header row; the file needs these columns: {names}")
    if not rows:
        raise ImportFileError("the file has a header but no data rows")
    return rows
