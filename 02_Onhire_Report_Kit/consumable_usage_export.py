"""Client copies of the per-product MMG consumable usage and handback register."""

from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import KeepTogether, LongTable, Paragraph, SimpleDocTemplate, TableStyle

from design_credit import DESIGN_ID
from stock_palette import PRINT_INKS


TITLE = "Consumables usage and MMG handback"
BALANCE = "Available to hand back to MMG"
AVERAGE_NET = "Average usage per shutdown"
QUANTITY_ROLES = {
    BALANCE: "available",
    AVERAGE_NET: "average",
    "Gross issued": "issued",
    "Gross issued observed": "issued",
    "Average issued per prior shut": "issued",
    "Credited / issued back": "returned",
    "Net usage this shutdown": "net",
    "Quantity issued": "issued",
    "Net issued": "net",
}
CURRENT_NOTE = (
    "All available consumable stock belongs to MMG. The handback column shows stock available "
    "at the SiteIQ sales stock snapshot. Physical delivery to MMG requires separate confirmation."
)
MOVEMENTS_NOTE = "Net usage is quantity issued less recorded credits."
HISTORY_NOTE = (
    "Average usage per shutdown is the mean net usage for the same product and unit across completed "
    "prior shutdowns. Recorded zeros count. Missing net usage and the current shutdown are excluded."
)
MATCH_NOTE = (
    "A changed stock code can match through a unique exact product description or a verified barcode "
    "when product specifications and units are compatible."
)
DARK, ORANGE, INK, DIM = "202D38", "F26222", "192732", "425563"


def numeric(value):
    if value is None:
        return "—"
    return format(value, ",")


def snapshot(value):
    if not value:
        return "Not recorded"
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo:
            stamp = stamp.astimezone(ZoneInfo("Australia/Brisbane"))
        return stamp.strftime("%d %b %Y %H:%M AEST")
    except (TypeError, ValueError):
        return str(value)


def issue_status(data):
    return "Final" if data.get("status") == "final" else "Provisional"


def recorded_unit(row):
    return row.get("unit") or "Not recorded"


def history_basis(rows):
    if any(prior_net(r) is not None for r in rows):
        return HISTORY_NOTE + " " + MATCH_NOTE
    return "No verified complete prior shutdown provides a comparable net usage average for these products. " + MATCH_NOTE


def prior_net(row):
    return row.get("average_net") if (row.get("net_shuts") or 0) > 0 else None


def match_details(current, record):
    if record.get("issued") is None:
        return None, None, None
    method = record.get("match_method")
    labels = {"description":"Exact product description", "equivalent":"Equivalent product specification", "barcode":"Verified barcode"}
    if method in labels:
        label = labels[method]
        return record.get("source_sku"), record.get("source_name"), label
    if record.get("source_sku") and record["source_sku"] != current.get("sku"):
        return record["source_sku"], record.get("source_name"), None
    return current.get("sku"), record.get("source_name"), "Same stock code"


def period_note(period):
    start, end = period.get("start"), period.get("end")
    if start and end:
        return f"{start} to {end}"
    observed = [x for x in [period.get("first_observed"), period.get("last_observed")] if x]
    if observed:
        return "Observed " + " to ".join(dict.fromkeys(observed))
    return "Dates not recorded"


def coverage_sources(periods):
    for period in periods:
        yield period
        for extra in period.get("additional_sources", []):
            yield {**extra, "label": period["label"], "source": extra["source"] + " (additional evidence)"}


def write_excel(path, data):
    wb = Workbook()
    wb.properties.title = TITLE
    wb.properties.creator = "Andrew Fisher"
    wb.properties.keywords = DESIGN_ID
    ws = wb.active
    ws.title = "Usage and handback"
    periods = data.get("history", [])
    rows = data.get("rows", [])
    by_period = {p["id"]: p for p in periods}

    def style_cell(cell, value, header=False, role=None):
        cell.value = value
        if isinstance(value, str):
            cell.data_type = "s"  # Report labels and stock codes are always literal text.
        ink = "FFFFFF" if header else INK
        if role and isinstance(value, (int, float)):
            ink = "FF" + PRINT_INKS[role].lstrip("#")
        cell.font = Font(name="Calibri", size=11, color=ink, bold=header)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        if header:
            cell.fill = PatternFill("solid", fgColor=DARK)

    def banner(sheet, columns, heading, subtitle):
        sheet.sheet_view.showGridLines = False
        subtitle += "  |  Created by Andrew Fisher"
        for rowno, text, colour, size in [(1, heading, DARK, 17), (2, subtitle, "EAF0F3", 11)]:
            sheet.merge_cells(start_row=rowno, start_column=1, end_row=rowno, end_column=columns)
            c = sheet.cell(rowno, 1)
            style_cell(c, text)
            c.fill = PatternFill("solid", fgColor=colour)
            c.font = Font(name="Calibri", size=size, color="FFFFFF" if rowno == 1 else INK, bold=True)
            sheet.row_dimensions[rowno].height = 34 if rowno == 1 else 29
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.oddFooter.left.text = "MyGear HQ  |  Coates · MMG Dugald River"
        sheet.oddFooter.center.text = "Created by Andrew Fisher"
        sheet.oddFooter.right.text = "Page &P of &N"

    def line(sheet, rowno, text, columns):
        sheet.merge_cells(start_row=rowno, start_column=1, end_row=rowno, end_column=columns)
        style_cell(sheet.cell(rowno, 1), text)
        sheet.row_dimensions[rowno].height = 29

    def grid(sheet, at, headings, widths, records, decimal_columns=()):
        for j, (name, width) in enumerate(zip(headings, widths), 1):
            style_cell(sheet.cell(at, j), name, True)
            sheet.column_dimensions[get_column_letter(j)].width = width
        sheet.row_dimensions[at].height = 34
        for i, rec in enumerate(records, at + 1):
            for j, v in enumerate(rec, 1):
                c = sheet.cell(i, j)
                style_cell(c, v, role=QUANTITY_ROLES.get(headings[j - 1]))
                if (i - at) % 2 == 0:
                    c.fill = PatternFill("solid", fgColor="EFF3F5")
                if j in decimal_columns:
                    c.number_format = "#,##0.00;-#,##0.00;0.00"
            sheet.row_dimensions[i].height = max(
                28,
                14 * (1 + max(len(str(v or "")) // max(1, int(w * 0.85)) for v, w in zip(rec, widths))),
            )
        last = max(sheet.max_row, at)
        sheet.auto_filter.ref = f"A{at}:{get_column_letter(len(headings))}{last}"
        sheet.print_title_rows = f"{at}:{at}"
        sheet.print_area = f"A1:{get_column_letter(len(headings))}{last}"

    label = f"{data.get('project') or 'MMG Dugald River'} · {issue_status(data)} · {data.get('source') or 'SiteIQ SALES_STOCK'} · {snapshot(data.get('as_at'))}"
    banner(ws, 10, TITLE, label)
    for at, note in enumerate(
        [
            CURRENT_NOTE,
            MOVEMENTS_NOTE,
            history_basis(rows),
            "Blank numeric cells mean the source value or qualifying history is unavailable. A recorded zero is shown as 0.",
        ],
        3,
    ):
        line(ws, at, note, 10)
    grid(
        ws,
        7,
        [
            "Product",
            "Stock code / SKU",
            "Source unit",
            BALANCE,
            "Quantity issued",
            "Net usage this shutdown",
            AVERAGE_NET,
            "Prior shuts with net usage",
            "Average issued per prior shut",
            "Prior shuts with gross issues",
        ],
        [40, 21, 13, 19, 13, 13, 18, 15, 18, 15],
        (
            (
                r["name"],
                r.get("sku") or "",
                recorded_unit(r),
                r.get("available_for_mmg"),
                r.get("issued"),
                r.get("net"),
                prior_net(r),
                r.get("net_shuts"),
                r.get("average_issued"),
                r.get("average_shuts"),
            )
            for r in rows
        ),
        (7, 9),
    )
    ws.freeze_panes = "D8"
    if not rows:
        line(ws, 8, "No product records available in this snapshot.", 10)
        ws.print_area = "A1:J8"

    hist = wb.create_sheet("Historical issues")
    banner(hist, 10, "Historical issues by product", label)
    line(hist, 3, "Gross issues are compared by matched product and unit. Only complete prior shutdowns with a recorded issue quantity enter the gross average. " + MATCH_NOTE, 10)
    listings = (
        (
            r["name"],
            r.get("sku") or "",
            recorded_unit(r),
            by_period.get(h["id"], {}).get("label", h["id"]),
            by_period.get(h["id"], {}).get("status", "unverified").capitalize(),
            h.get("issued"),
            "Yes" if h.get("qualified") else "No",
            *match_details(r, h),
        )
        for r in rows
        for h in (r.get("history") or [])
    )
    grid(
        hist,
        4,
        [
            "Product",
            "Stock code / SKU",
            "Source unit",
            "Prior shutdown",
            "Coverage",
            "Gross issued",
            "In average",
            "Original stock code",
            "Original product description",
            "Product match",
        ],
        [39, 22, 18, 33, 18, 16, 15, 22, 39, 26],
        listings,
    )
    hist.freeze_panes = "D5"
    if hist.max_row == 4:
        line(hist, 5, "No product-level historical quantities are available.", 10)
        hist.print_area = "A1:J5"

    product_sources = [s for s in data.get("product_sources", []) if s.get("rows")]
    if product_sources:
        original = wb.create_sheet("Original stock codes")
        banner(original, 11, "SiteIQ source audit by original stock code", label)
        line(original, 3, "Filter by shutdown and source before comparing quantities. Sales Stock and Transactions can cover the same issues. Blank fields indicate unavailable evidence.", 11)
        grid(
            original,
            4,
            ["Prior shutdown", "Original stock code", "Product", "Source unit", "Gross issued",
             "Credited / issued back", "Net issued", "Issue entries", "Source", "Reporting period",
             "Source snapshot (AEST)"],
            [20, 22, 38, 13, 15, 18, 15, 13, 36, 30, 25],
            (
                (source["label"], str(row["sku"]), row.get("name"), row.get("unit") or None,
                 row.get("issued"), row.get("credited"), row.get("net"), row.get("issue_entries"),
                 source["source"], period_note(source), snapshot(source["as_at"]) if source.get("as_at") else None)
                for source in product_sources
                for row in source["rows"]
            ),
        )
        original.freeze_panes = "D5"

    cov = wb.create_sheet("Source coverage")
    banner(cov, 5, "Sources and coverage", label)
    line(
        cov,
        3,
        "Coverage describes each source period. Observed dates alone do not establish a complete shutdown.",
        5,
    )
    grid(
        cov,
        4,
        ["Prior shutdown", "Coverage", "Date range", "Observed days", "Source"],
        [34, 19, 42, 16, 50],
        (
            (
                p["label"],
                p.get("status", "unverified").capitalize(),
                period_note(p),
                p.get("days_observed"),
                p.get("source") or "Not recorded",
            )
            for p in coverage_sources(periods)
        ),
    )
    cov.freeze_panes = "A5"
    at = cov.max_row + 1
    if not periods:
        line(cov, at, "No historical shutdown sources available.", 5)
        at += 1
    for note in data.get("warnings", []):
        line(cov, at, str(note), 5)
        at += 1
    cov.print_area = f"A1:E{cov.max_row}"

    observations = [
        (
            row["name"],
            row.get("sku") or "",
            recorded_unit(row),
            by_period.get(period["id"], {}).get("label", period["id"]),
            extra.get("source") or "Not recorded",
            period_note(extra),
            snapshot(extra["as_at"]) if extra.get("as_at") else None,
            extra.get("issued"),
            *match_details(row, extra),
        )
        for row in rows
        for period in row.get("history", [])
        for extra in period.get("observations", [])
    ]
    if observations:
        sheet = wb.create_sheet("Additional observations")
        banner(sheet, 11, "Additional historical observations", label)
        line(
            sheet,
            3,
            "These additional sources overlap the primary history. Their observations are excluded from totals and averages.",
            11,
        )
        grid(
            sheet,
            4,
            [
                "Product",
                "Stock code / SKU",
                "Source unit",
                "Prior shutdown",
                "Additional source",
                "Observation date range",
                "Source snapshot",
                "Gross issued observed",
                "Original stock code",
                "Original product description",
                "Product match",
            ],
            [39, 22, 18, 33, 37, 34, 26, 17, 22, 39, 26],
            observations,
        )
        sheet.freeze_panes = "D5"
    wb.save(path)


def write_pdf(path, data, logo=None):
    width, height = A4
    margin = 30
    usable = width - 2 * margin - 12
    colour = lambda value: colors.HexColor("#" + value)
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        title=TITLE,
        author="Andrew Fisher",
        creator="MyGear HQ · Created by Andrew Fisher",
        keywords=[DESIGN_ID],
        leftMargin=margin,
        rightMargin=margin,
        topMargin=62,
        bottomMargin=37,
    )
    client_logo = ImageReader(str(logo)) if logo and Path(logo).is_file() else None
    body = ParagraphStyle(
        "body", fontName="Helvetica", fontSize=9.2, leading=12.2, textColor=colour(INK), spaceAfter=4
    )
    heading = ParagraphStyle(
        "section",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=13.5,
        leading=17,
        spaceBefore=9,
        spaceAfter=4,
        keepWithNext=True,
    )
    title = ParagraphStyle("title", parent=heading, fontSize=21, leading=24, spaceBefore=0)
    small = ParagraphStyle("meta", parent=body, fontSize=8.3, leading=10.5, textColor=colour(DIM))
    cell = ParagraphStyle("cell", parent=body, fontSize=8.6, leading=10.8, spaceAfter=0)
    value = ParagraphStyle("value", parent=cell, alignment=TA_RIGHT)
    quantity_styles = {
        column: ParagraphStyle(column, parent=value, textColor=colors.HexColor(PRINT_INKS[role]))
        for column, role in QUANTITY_ROLES.items()
    }
    th = ParagraphStyle(
        "th", parent=cell, fontSize=8.1, leading=9.5, textColor=colors.white, fontName="Helvetica-Bold"
    )

    def p(text, style=body):
        return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)

    def frame(canvas, _document):
        canvas.saveState()
        canvas.setFillColor(colour(DARK))
        canvas.rect(0, height - 47, width, 47, fill=1, stroke=0)
        canvas.setFillColor(colour(ORANGE))
        canvas.rect(0, height - 49, width, 2, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 14)
        canvas.drawString(margin, height - 30, "COATES")
        if client_logo:
            canvas.drawImage(
                client_logo,
                margin + 80,
                height - 39,
                37,
                30,
                mask="auto",
                preserveAspectRatio=True,
                anchor="c",
            )
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(width - margin, height - 28, "MyGear HQ  /  MMG Dugald River")
        canvas.setStrokeColor(colour("D4DFE3"))
        canvas.line(margin, 29, width - margin, 29)
        canvas.setFillColor(colour(DIM))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(margin, 16, "Consumables usage and MMG handback  |  Created by Andrew Fisher")
        canvas.drawRightString(width - margin, 16, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    def table(labels, records, widths):
        tbl = LongTable(
            [[p(label, th) for label in labels], *records],
            colWidths=[usable * w for w in widths],
            repeatRows=1,
            splitInRow=1,
            hAlign="LEFT",
        )
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colour(DARK)),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colour("EFF3F5")]),
                    ("LINEBELOW", (0, 0), (-1, 0), 1.35, colour(ORANGE)),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.3, colour("D4DFE3")),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return tbl

    rows = data.get("rows", [])
    periods = data.get("history", [])
    flow = [
        p(TITLE, title),
        p(f"{data.get('project') or 'MMG Dugald River'} · {issue_status(data)}", heading),
        p(
            f"Stock snapshot · {snapshot(data.get('as_at'))} · {data.get('source') or 'SiteIQ SALES_STOCK'}",
            small,
        ),
        p(CURRENT_NOTE),
        p(MOVEMENTS_NOTE),
        p(history_basis(rows)),
    ]
    if issue_status(data) == "Provisional":
        flow.append(
            p(
                "Provisional figures may change with later SiteIQ exports before shutdown close-out.",
                small,
            )
        )
    has_units = any(r.get("unit") for r in rows)
    legend = "A dash means unavailable. Zero is a recorded quantity."
    if rows and not has_units:
        legend += " The sales export does not specify units of measure."
    flow.extend([p("Usage by product", heading), p(legend, small)])
    if rows:
        columns = [
            ("available_for_mmg", BALANCE),
            ("issued", "Quantity issued"),
            ("net", "Net usage this shutdown"),
            ("average_net", AVERAGE_NET),
            ("net_shuts", "Prior shuts with net usage"),
        ]
        records = []
        for r in rows:
            label = escape(str(r["name"]))
            if r.get("sku"):
                label += '<br/><font size="7.9" color="#425563">' + escape(str(r["sku"])) + "</font>"
            amounts = [prior_net(r) if k == "average_net" else r.get(k) for k, _ in columns]
            records.append(
                [
                    Paragraph(label, cell),
                    *([p(recorded_unit(r), cell)] if has_units else []),
                    *[
                        p(numeric(amount), quantity_styles.get(title, value) if amount is not None else value)
                        for amount, (_, title) in zip(amounts, columns)
                    ],
                ]
            )
        labels = [
            "Product / stock code",
            *(["Source unit"] if has_units else []),
            *(title for _, title in columns),
        ]
        widths = (
            [0.35, 0.097, 0.135, 0.093, 0.083, 0.135, 0.107]
            if has_units
            else [0.39, 0.155, 0.104, 0.095, 0.145, 0.111]
        )
        quantities = table(labels, records, widths)
        handback = labels.index(BALANCE)
        quantities.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (handback, 0), (handback, 0), colors.HexColor(PRINT_INKS["available"])),
                ]
            )
        )
        flow.append(quantities)
    else:
        flow.append(p("No product records available in this snapshot."))
    coverage = [p("Historical coverage", heading)]
    if periods:
        history_rows = [
            [
                p(h["label"], cell),
                p(h.get("status", "unverified").capitalize(), cell),
                p(period_note(h), cell),
                p(h.get("source") or "Not recorded", cell),
            ]
            for h in coverage_sources(periods)
        ]
        coverage.append(
            table(
                ["Prior shutdown", "Coverage", "Date range", "Source"],
                history_rows,
                [0.25, 0.15, 0.29, 0.31],
            )
        )
    else:
        coverage.append(p("No historical shutdown sources available."))
    if not periods or len(history_rows) <= 10:
        flow.append(KeepTogether(coverage))
    else:
        flow.extend(coverage)
    for note in data.get("warnings", []):
        flow.append(p(note, small))
    doc.build(flow, onFirstPage=frame, onLaterPages=frame)


def write_exports(data, folder, *, logo=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        root = Path(tmp)
        write_pdf(root / "consumables-usage.pdf", data, logo)
        write_excel(root / "consumables-usage.xlsx", data)
        for suffix in ("pdf", "xlsx"):
            name = "consumables-usage." + suffix
            (root / name).replace(folder / name)
