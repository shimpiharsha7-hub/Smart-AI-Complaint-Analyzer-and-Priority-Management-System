"""Aggregations and PDF / Excel exports for the Admin reports."""
import io
from collections import Counter, OrderedDict, defaultdict
from statistics import mean, median

from django.db.models import Count
from django.db.models.functions import TruncMonth, TruncYear
from django.utils import timezone

from core.models import SystemSetting

from .models import CATEGORY_CHOICES, Priority, Status


def _hours(c):
    return (c.resolved_at - c.created_at).total_seconds() / 3600


def build_report(qs):
    system = SystemSetting.load()
    rows = list(qs.select_related("department", "assigned_to"))
    total = len(rows)
    status = Counter(r.status for r in rows)
    resolved = [r for r in rows if r.status == Status.RESOLVED and r.resolved_at]

    def table(key_fn, order=None):
        groups = defaultdict(list)
        for r in rows:
            groups[key_fn(r)].append(r)
        keys = order or sorted(groups)
        out = []
        for k in keys:
            g = groups.get(k, [])
            res = [r for r in g if r.status == Status.RESOLVED and r.resolved_at]
            out.append({
                "name": k, "total": len(g),
                "open": sum(1 for r in g if r.is_open),
                "resolved": len(res),
                "rejected": sum(1 for r in g if r.status == Status.REJECTED),
                "high": sum(1 for r in g if r.priority == "HIGH"),
                "overdue": sum(1 for r in g if r.is_overdue(system)),
                "avg_hours": round(mean(_hours(r) for r in res), 1) if res else None,
            })
        return out

    by_department = table(lambda r: r.department.name)
    by_category = [x for x in table(lambda r: r.category, [c for c, _ in CATEGORY_CHOICES]) if x["total"]]
    by_priority = table(lambda r: r.get_priority_display(), [p.label for p in Priority])

    # staff performance (only staff who have/had complaints in this set)
    staff_rows = defaultdict(list)
    for r in rows:
        if r.assigned_to:
            staff_rows[r.assigned_to].append(r)
    staff = []
    for u, g in sorted(staff_rows.items(), key=lambda kv: kv[0].display_name):
        res = [r for r in g if r.status == Status.RESOLVED and r.resolved_at]
        within = [r for r in res if _hours(r) <= system.sla_hours(r.priority)]
        staff.append({
            "name": u.display_name, "username": u.username, "assigned": len(g),
            "open": sum(1 for r in g if r.is_open), "resolved": len(res),
            "overdue": sum(1 for r in g if r.is_overdue(system)),
            "avg_hours": round(mean(_hours(r) for r in res), 1) if res else None,
            "sla_rate": round(100 * len(within) / len(res)) if res else None,
        })

    monthly = OrderedDict()
    for m in (qs.annotate(m=TruncMonth("created_at")).values("m").annotate(n=Count("id")).order_by("m")):
        monthly[m["m"].strftime("%b %Y")] = m["n"]
    yearly = OrderedDict((y["y"].strftime("%Y"), y["n"]) for y in
                         qs.annotate(y=TruncYear("created_at")).values("y").annotate(n=Count("id")).order_by("y"))

    hours = [_hours(r) for r in resolved]
    return {
        "generated_at": timezone.localtime(),
        "total": total,
        "status": {s.label: status.get(s.value, 0) for s in Status},
        "resolution_rate": round(100 * len(resolved) / total) if total else 0,
        "avg_resolution_hours": round(mean(hours), 1) if hours else None,
        "median_resolution_hours": round(median(hours), 1) if hours else None,
        "overdue": sum(1 for r in rows if r.is_overdue(system)),
        "by_department": by_department, "by_category": by_category, "by_priority": by_priority,
        "staff": staff, "monthly": monthly, "yearly": yearly,
        "ai_reviewed": sum(1 for r in rows if r.reviewed_at),
        "ai_corrected": sum(1 for r in rows if r.category_overridden or r.priority_overridden),
    }


# ----------------------------------------------------------------- Excel
def _xlsx_sheet(wb, title, headers, data, first=False):
    from openpyxl.styles import Alignment, Font, PatternFill
    ws = wb.active if first else wb.create_sheet()
    ws.title = title[:31]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F766E")
        cell.alignment = Alignment(vertical="center")
    for row in data:
        ws.append(["" if v is None else v for v in row])
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(12, width + 2), 60)
    ws.freeze_panes = "A2"
    return ws


def complaints_xlsx(qs):
    from openpyxl import Workbook
    wb = Workbook()
    rows = []
    for c in qs.select_related("student", "department", "assigned_to", "ai_prediction"):
        ai = getattr(c, "ai_prediction", None)
        rows.append([c.code, c.title, c.department.name, c.category, c.get_priority_display(),
                     c.get_status_display(), c.student.display_name,
                     c.assigned_to.display_name if c.assigned_to else "",
                     timezone.localtime(c.created_at).strftime("%Y-%m-%d %H:%M"),
                     timezone.localtime(c.resolved_at).strftime("%Y-%m-%d %H:%M") if c.resolved_at else "",
                     ai.predicted_category if ai else "", round(ai.category_confidence * 100) if ai else "",
                     ai.predicted_priority if ai else "", round(ai.priority_confidence * 100) if ai else "",
                     "Yes" if c.category_overridden or c.priority_overridden else "No"])
    _xlsx_sheet(wb, "Complaints", ["Complaint ID", "Title", "Department", "Category", "Priority", "Status",
                                   "Student", "Assigned staff", "Submitted", "Resolved", "AI category",
                                   "AI category conf. %", "AI priority", "AI priority conf. %", "AI corrected"],
                rows, first=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def report_xlsx(rep, scope_label):
    from openpyxl import Workbook
    wb = Workbook()
    _xlsx_sheet(wb, "Summary", ["Metric", "Value"], [
        ["Scope", scope_label], ["Generated", rep["generated_at"].strftime("%Y-%m-%d %H:%M")],
        ["Total complaints", rep["total"]], *[[f"Status: {k}", v] for k, v in rep["status"].items()],
        ["Resolution rate %", rep["resolution_rate"]], ["Average resolution (hours)", rep["avg_resolution_hours"]],
        ["Median resolution (hours)", rep["median_resolution_hours"]], ["Overdue (past SLA)", rep["overdue"]],
        ["AI predictions reviewed", rep["ai_reviewed"]], ["AI predictions corrected", rep["ai_corrected"]],
    ], first=True)
    head = ["Name", "Total", "Open", "Resolved", "Rejected", "High priority", "Overdue", "Avg resolution (h)"]
    keys = ["name", "total", "open", "resolved", "rejected", "high", "overdue", "avg_hours"]
    for title, key in (("Departments", "by_department"), ("Categories", "by_category"), ("Priorities", "by_priority")):
        _xlsx_sheet(wb, title, head, [[r[k] for k in keys] for r in rep[key]])
    _xlsx_sheet(wb, "Staff performance", ["Staff", "Username", "Assigned", "Open", "Resolved", "Overdue",
                                          "Avg resolution (h)", "Resolved within SLA %"],
                [[s["name"], s["username"], s["assigned"], s["open"], s["resolved"], s["overdue"], s["avg_hours"],
                  s["sla_rate"]] for s in rep["staff"]])
    _xlsx_sheet(wb, "Monthly", ["Month", "Complaints"], list(rep["monthly"].items()))
    _xlsx_sheet(wb, "Yearly", ["Year", "Complaints"], list(rep["yearly"].items()))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------- PDF
def _pdf_doc(buf, landscape_mode=False):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.platypus import SimpleDocTemplate
    size = landscape(A4) if landscape_mode else A4
    return SimpleDocTemplate(buf, pagesize=size, leftMargin=36, rightMargin=36, topMargin=40, bottomMargin=36)


def _pdf_table(data, widths=None):
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _styles():
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=ss["Title"], fontSize=17, spaceAfter=4, alignment=0),
        "sub": ParagraphStyle("s", parent=ss["Normal"], fontSize=9, textColor="#475569", spaceAfter=12),
        "h": ParagraphStyle("h", parent=ss["Heading2"], fontSize=12, spaceBefore=12, spaceAfter=6),
        "cell": ParagraphStyle("c", parent=ss["Normal"], fontSize=8, leading=10),
    }


def report_pdf(rep, scope_label):
    from reportlab.platypus import Paragraph, Spacer
    system = SystemSetting.load()
    st = _styles()
    buf = io.BytesIO()
    doc = _pdf_doc(buf)
    els = [Paragraph(f"{system.college_name} · Complaint Report", st["title"]),
           Paragraph(f"Scope: {scope_label} · Generated {rep['generated_at']:%d %b %Y %H:%M}", st["sub"])]
    summary = [["Metric", "Value"], ["Total complaints", rep["total"]],
               *[[k, v] for k, v in rep["status"].items()],
               ["Resolution rate", f"{rep['resolution_rate']}%"],
               ["Average resolution time", f"{rep['avg_resolution_hours']} h" if rep["avg_resolution_hours"] is not None else "—"],
               ["Overdue (past SLA)", rep["overdue"]],
               ["AI predictions reviewed / corrected", f"{rep['ai_reviewed']} / {rep['ai_corrected']}"]]
    els += [Paragraph("Summary", st["h"]), _pdf_table(summary, [220, 120])]
    head = ["Name", "Total", "Open", "Resolved", "Rejected", "High", "Overdue", "Avg h"]
    keys = ["name", "total", "open", "resolved", "rejected", "high", "overdue", "avg_hours"]
    for title, key in (("Department-wise", "by_department"), ("Category-wise", "by_category"),
                       ("Priority-wise", "by_priority")):
        data = [head] + [["—" if r[k] is None else r[k] for k in keys] for r in rep[key]]
        els += [Paragraph(title, st["h"]), _pdf_table(data, [150, 45, 45, 55, 55, 45, 50, 50])]
    data = [["Staff", "Assigned", "Open", "Resolved", "Overdue", "Avg h", "Within SLA"]] + [
        [s["name"], s["assigned"], s["open"], s["resolved"], s["overdue"],
         "—" if s["avg_hours"] is None else s["avg_hours"], "—" if s["sla_rate"] is None else f"{s['sla_rate']}%"]
        for s in rep["staff"]]
    els += [Paragraph("Staff performance", st["h"]), _pdf_table(data, [150, 55, 45, 55, 55, 50, 65])]
    if rep["monthly"]:
        els += [Paragraph("Monthly volume", st["h"]),
                _pdf_table([["Month", "Complaints"]] + [[k, v] for k, v in rep["monthly"].items()], [150, 80])]
    els.append(Spacer(1, 12))
    doc.build(els)
    return buf.getvalue()


def complaints_pdf(qs, scope_label):
    from reportlab.platypus import Paragraph
    system = SystemSetting.load()
    st = _styles()
    buf = io.BytesIO()
    doc = _pdf_doc(buf, landscape_mode=True)
    data = [["ID", "Title", "Department", "Category", "Priority", "Status", "Assigned to", "Submitted"]]
    for c in qs.select_related("department", "assigned_to")[:1000]:
        data.append([c.code, Paragraph(c.title, st["cell"]), Paragraph(c.department.name, st["cell"]), c.category,
                     c.get_priority_display(), c.get_status_display(),
                     c.assigned_to.display_name if c.assigned_to else "—",
                     timezone.localtime(c.created_at).strftime("%d %b %Y")])
    els = [Paragraph(f"{system.college_name} · Complaint List", st["title"]),
           Paragraph(f"{scope_label} · {len(data) - 1} complaints · generated "
                     f"{timezone.localtime():%d %b %Y %H:%M}", st["sub"]),
           _pdf_table(data, [85, 190, 110, 95, 55, 65, 100, 70])]
    doc.build(els)
    return buf.getvalue()
