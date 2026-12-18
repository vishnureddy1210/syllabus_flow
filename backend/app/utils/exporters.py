import csv
import io
from datetime import datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.analytics import AnalyticsSummaryOut

CSV_HEADERS = [
    "Subject",
    "Unit",
    "Chapter",
    "Topic",
    "Status",
    "Priority",
    "Difficulty",
    "Estimated Minutes",
    "Actual Minutes",
    "Completed At",
]

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def sanitize_csv_cell(value: Any) -> str:
    """Prevent CSV formula injection by prefixing dangerous leading characters."""
    text = "" if value is None else str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def generate_progress_csv(rows: list[dict[str, Any]]) -> bytes:
    """Generate a UTF-8 CSV report of all syllabus topics."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADERS)

    for row in rows:
        writer.writerow(
            [
                sanitize_csv_cell(row.get("subject", "")),
                sanitize_csv_cell(row.get("unit", "")),
                sanitize_csv_cell(row.get("chapter", "")),
                sanitize_csv_cell(row.get("topic", "")),
                sanitize_csv_cell(row.get("status", "")),
                sanitize_csv_cell(row.get("priority", "")),
                sanitize_csv_cell(row.get("difficulty", "")),
                sanitize_csv_cell(row.get("estimated_minutes", "")),
                sanitize_csv_cell(row.get("actual_minutes", "")),
                sanitize_csv_cell(row.get("completed_at", "")),
            ]
        )

    return buf.getvalue().encode("utf-8")


def _styled_table(data: list[list[str]], col_widths: list[int] | None = None) -> Table:
    table = Table(data, colWidths=col_widths, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4f46e5")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ]
        )
    )
    return table


def generate_progress_pdf(
    summary: AnalyticsSummaryOut,
    student_name: str | None = None,
    student_email: str | None = None,
) -> bytes:
    """Generate a formal academic progress PDF report using ReportLab."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=48,
        rightMargin=48,
        topMargin=48,
        bottomMargin=48,
    )
    styles = getSampleStyleSheet()
    story: list[Any] = []

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    student_label = student_name or student_email or "Student"
    if student_name and student_email:
        student_label = f"{student_name} ({student_email})"

    story.append(Paragraph("SyllabusFlow Progress Report", styles["Title"]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"Student: {student_label}", styles["Normal"]))
    story.append(Paragraph(f"Generated: {generated_at}", styles["Normal"]))
    story.append(Spacer(1, 16))

    # 1. Overall Progress Summary Table
    story.append(Paragraph("Overall Progress Summary", styles["Heading2"]))
    story.append(Spacer(1, 6))
    overall = summary.overall
    overall_rows = [
        ["Metric", "Value"],
        ["Total Subjects", str(overall.total_subjects)],
        ["Total Units", str(overall.total_units)],
        ["Total Topics", str(overall.total_topics)],
        ["Completed Topics", str(overall.completed_topics)],
        ["In Progress Topics", str(overall.in_progress_topics)],
        ["Not Started Topics", str(overall.not_started_topics)],
        ["Needs Revision Topics", str(overall.needs_revision_topics)],
        ["Overall Completion", f"{overall.completion_percentage:.1f}%"],
    ]
    story.append(_styled_table(overall_rows, col_widths=[240, 160]))
    story.append(Spacer(1, 16))

    # 2. Subject-Wise Completion Breakdown
    story.append(Paragraph("Subject-Wise Completion", styles["Heading2"]))
    story.append(Spacer(1, 6))
    subj_rows = [["Subject", "Code", "Completed", "Total", "Remaining", "Completion %"]]
    if summary.subject_completion:
        for s in summary.subject_completion:
            subj_rows.append(
                [
                    s.subject_name[:40],
                    s.code or "-",
                    str(s.completed_topics),
                    str(s.total_topics),
                    str(s.remaining_topics),
                    f"{s.completion_percentage:.1f}%",
                ]
            )
    else:
        subj_rows.append(["No active subjects", "-", "0", "0", "0", "0.0%"])
    story.append(_styled_table(subj_rows, col_widths=[180, 65, 65, 55, 65, 80]))
    story.append(Spacer(1, 16))

    # 3. Revision & Study Activity Summary
    story.append(Paragraph("Revision & Study Activity Summary", styles["Heading2"]))
    story.append(Spacer(1, 6))
    rev = summary.revision_performance
    activity_rows = [
        ["Metric", "Value"],
        ["Completed Study Sessions", str(overall.completed_sessions_count)],
        ["Total Study Minutes Logged", str(overall.total_study_minutes)],
        ["Active Revision Schedules", str(rev.total_scheduled)],
        ["Total Revisions Completed", str(rev.total_revisions_completed)],
        ["Revisions Due Today", str(rev.due_today)],
        ["Revisions Overdue", str(rev.overdue)],
        ["Revisions Upcoming", str(rev.upcoming)],
    ]
    story.append(_styled_table(activity_rows, col_widths=[240, 160]))

    doc.build(story)
    return buf.getvalue()
