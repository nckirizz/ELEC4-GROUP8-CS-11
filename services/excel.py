"""Excel (.xlsx) downloads built with openpyxl.

Every sheet looks the same: a title block (system name, what the sheet holds, the filters used and
when it was made), then a real Excel table with a green header, banded rows, filter arrows, a frozen
header row, columns wide enough for their contents (no ##### for dates) and an optional totals row.
"""
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

GREEN = "0F7A35"
SOFT = "E6F4EA"
BAND = "F4FAF6"                 # every other data row
LINE = Side(style="thin", color="CFE6D6")
# Status words get a colour so problems stand out.
STATUS_COLOURS = {"Compliant": GREEN, "Resolved": GREEN, "Needs improvement": "C0392B", "Open": "C0392B"}
GREY = "5A6B60"

# Number formats per column kind.
FORMATS = {
    "date": "mmm d, yyyy",       # shows "Nov 30, 2026", stored as a real date (sorts and filters)
    "kg": '#,##0.0" kg"',        # 1,234.5 kg, still a number Excel can add up
    "percent": "0.0%",           # 0.586 shows as 58.6%
    "int": "#,##0",
    "text": "@",
}

TITLE_ROWS = 4                   # title, subtitle, filters/time, blank; the table starts on row 5


def _width(value, kind):
    """A comfortable column width (in characters) for one value."""
    if kind == "date":
        return 14
    if kind == "kg":
        return len(f"{value:,.1f} kg") + 2 if isinstance(value, (int, float)) else 12
    if kind == "percent":
        return 9
    return len(str(value if value is not None else "")) + 4


def add_sheet(wb, name, title, subtitle, headers, rows, kinds, totals=None):
    """Add one formatted sheet.

    headers -- column titles; rows -- lists of values; kinds -- one of FORMATS per column;
    totals  -- optional {column index: "sum"} to add a totals row with SUM formulas.
    """
    ws = wb.create_sheet(name[:31])
    ncols = len(headers)
    last_col = get_column_letter(ncols)

    # Title block
    ws["A1"] = title
    ws["A1"].font = Font(name="Calibri", size=16, bold=True, color=GREEN)
    ws["A2"] = subtitle
    ws["A2"].font = Font(name="Calibri", size=11, color=GREY)
    ws["A3"] = "Generated " + datetime.now().strftime("%B %d, %Y %I:%M %p") + " · sample data for demonstration only"
    ws["A3"].font = Font(name="Calibri", size=9, italic=True, color=GREY)
    # (not merged: the title simply runs on to the right, so it is never cut off)
    ws.row_dimensions[1].height = 24

    # Header and data
    head_row = TITLE_ROWS + 1
    for c, text in enumerate(headers, start=1):
        cell = ws.cell(row=head_row, column=c, value=text)
        cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(bottom=Side(style="medium", color=GREEN))
    ws.row_dimensions[head_row].height = 22

    widths = [len(h) + 4 for h in headers]
    for r, row in enumerate(rows, start=head_row + 1):
        for c, (value, kind) in enumerate(zip(row, kinds), start=1):
            if kind == "date" and isinstance(value, str):
                value = date.fromisoformat(value)
            cell = ws.cell(row=r, column=c, value=value)
            cell.number_format = FORMATS[kind]
            cell.border = Border(bottom=LINE)
            if (r - head_row) % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=BAND)
            if kind in ("kg", "percent", "int"):
                cell.alignment = Alignment(horizontal="right", indent=1)
            else:
                cell.alignment = Alignment(horizontal="left", indent=1)
            if value in STATUS_COLOURS:
                cell.font = Font(name="Calibri", bold=True, color=STATUS_COLOURS[value])
            widths[c - 1] = max(widths[c - 1], _width(value, kind))

    last_row = head_row + max(len(rows), 1)
    if not rows:                                  # a table needs at least one data row
        ws.cell(row=head_row + 1, column=1, value="No records match these filters.")

    # A real Excel table, so every column gets filter and sort arrows. The colours are set on the
    # cells above, so the sheet looks the same in Excel, Google Sheets and LibreOffice.
    table = Table(displayName=("T_" + "".join(ch for ch in name if ch.isalnum()))[:30],
                  ref=f"A{head_row}:{last_col}{last_row}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    ws.add_table(table)

    # Totals row under the table
    if totals and rows:
        tr = last_row + 1
        ws.cell(row=tr, column=1, value="Total").font = Font(name="Calibri", bold=True)
        top = Border(top=Side(style="double", color=GREEN))
        for c in range(1, ncols + 1):
            cell = ws.cell(row=tr, column=c)
            cell.border = top
            cell.fill = PatternFill("solid", fgColor=SOFT)
        for c, how in totals.items():
            col = get_column_letter(c + 1)
            cell = ws.cell(row=tr, column=c + 1, value=f"=SUM({col}{head_row + 1}:{col}{last_row})")
            cell.font = Font(name="Calibri", bold=True)
            cell.number_format = FORMATS[kinds[c]]
            cell.alignment = Alignment(horizontal="right")

    for c, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(c)].width = min(max(w, 8), 45)

    # Easy to read and print
    ws.freeze_panes = f"A{head_row + 1}"
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{head_row}:{head_row}"
    ws.oddFooter.center.text = "Page &P of &N"
    return ws


def workbook():
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def to_bytes(wb):
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
