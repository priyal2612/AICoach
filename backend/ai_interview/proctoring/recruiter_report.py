"""The proctoring report a recruiter downloads (PDF) for one proctored interview.

Built on request from what is stored (events, flags, consent), so it always reflects the latest reviews and is
never kept as a file of its own - the retention of events and flags covers it. It carries the same facts the
candidate sees in their report (activity.summary) plus the timeline, and says plainly that signals are not a
verdict. Every download is audited.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ai_interview.models import Consent, InterviewSession
from ai_interview.proctoring import activity
from ai_interview.proctoring.review_service import flag_dict

MAX_TIMELINE = 300
NOTE = ("These are signals measured by the candidate's own browser during the interview, with their consent. "
        "A flag means a person should look at it; it is not a finding of misconduct and does not change the "
        "interview score. Faces were counted and their direction measured, never identified.")


def _dur(ms: int | None) -> str:
    if not ms:
        return "-"
    s = round(ms / 1000)
    return f"{s // 60}m {s % 60:02d}s" if s >= 60 else f"{s}s"


def _when(dt: datetime | None) -> str:
    return timezone.localtime(dt).strftime("%d %b %Y, %H:%M %Z") if dt else "-"


def _offset(at: datetime, start: datetime | None) -> str:
    if start is None:
        return timezone.localtime(at).strftime("%H:%M:%S")
    s = max(0, int((at - start).total_seconds()))
    return f"{s // 60:02d}:{s % 60:02d}"


def _consent(consent: Consent | None) -> str:
    if consent is None or not consent.granted:
        return "not given - nothing was collected"
    return f"given ({consent.text_version})" + (", later withdrawn" if consent.withdrawn_at else "")


def _candidate(session: InterviewSession) -> str:
    u: Any = session.user
    name = (u.get_full_name() or u.username).strip()
    return f"{name} ({u.email})" if getattr(u, "email", "") else name


def _table(rows: list[list[Any]], widths: list[float]) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
    ]))
    return t


def build(session: InterviewSession) -> bytes:
    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("small", parent=body, fontSize=8.5, textColor=colors.HexColor("#475569"))
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12.5, spaceBefore=10, spaceAfter=4)
    cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=11.5)

    summary = activity.summary(session) or {"signals": [], "flags": [], "consented": False}
    flags = [flag_dict(f) for f in session.review_flags.order_by("created_at")]
    consent = session.consents.filter(kind=Consent.Kind.PROCTORING).first()
    events = list(session.proctoring_events.order_by("at")[:MAX_TIMELINE + 1])
    open_flags = sum(1 for f in flags if f["status"] == "open")

    out: list[Any] = [Paragraph("Proctoring report", styles["Title"])]
    facts = [
        ["Candidate", _candidate(session)],
        ["Interview", Paragraph(f"{session.role} ({session.seniority}) - {session.get_assessment_mode_display()}, "
                                f"{session.get_interaction_channel_display()}, {session.get_purpose_display()}", cell)],
        ["Started / ended", f"{_when(session.started_at)}  to  {_when(session.ended_at)}"],
        ["Session id", str(session.pk)],
        ["Proctoring consent", _consent(consent)],
        ["Generated", _when(timezone.now())],
    ]
    details = Table(facts, colWidths=[38 * mm, 132 * mm])
    details.setStyle(TableStyle([
        ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 9),
        ("FONT", (1, 0), (1, -1), "Helvetica", 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
    ]))
    out.append(details)

    out.append(Paragraph("Outcome", h2))
    if not flags:
        verdict = "Nothing was flagged for review."
    else:
        verdict = (f"{len(flags)} item(s) flagged for review: {open_flags} still open, "
                   f"{len(flags) - open_flags} reviewed.")
    out.append(Paragraph(verdict, body))

    out.append(Paragraph("Flags for review", h2))
    if flags:
        rows: list[list[Any]] = [["Rule", "What was seen", "Status", "Reviewer note"]]
        rows += [[f["rule"].replace("_", " "), Paragraph(f["summary"], cell), f["status"],
                  Paragraph(f["review_note"] or "-", cell)] for f in flags]
        out.append(_table(rows, [30 * mm, 70 * mm, 20 * mm, 50 * mm]))
    else:
        out.append(Paragraph("None.", body))

    out.append(Paragraph("Everything observed", h2))
    if summary["signals"]:
        rows = [["Signal", "Times", "Total time", "Longest"]]
        rows += [[Paragraph(s["label"], cell), str(s["count"]), _dur(s["total_ms"]), _dur(s["longest_ms"])]
                 for s in summary["signals"]]
        out.append(_table(rows, [85 * mm, 20 * mm, 32 * mm, 33 * mm]))
    else:
        out.append(Paragraph("No signals were recorded.", body))

    out.append(Paragraph("Timeline", h2))
    if events:
        start = session.started_at
        rows = [["At (mm:ss)", "Signal", "Lasted"]]
        rows += [[_offset(e.at, start), activity.LABELS.get(e.kind, e.kind), _dur(e.duration_ms)]
                 for e in events[:MAX_TIMELINE]]
        out.append(_table(rows, [28 * mm, 110 * mm, 32 * mm]))
        if len(events) > MAX_TIMELINE:
            out.append(Paragraph(f"Only the first {MAX_TIMELINE} signals are listed.", small))
    else:
        out.append(Paragraph("No signals were recorded.", body))

    out += [Spacer(1, 4 * mm), Paragraph(NOTE, small)]

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                      bottomMargin=18 * mm, title="Proctoring report", author="KonnectNXT AI Interview").build(out)
    return buf.getvalue()


def filename(session: InterviewSession) -> str:
    """The same name as the copy kept in GCS: practice_<role>_proctoring_<date>_<ref>.pdf."""
    from ai_interview.storage_names import session_key

    return session_key(session, "proctoring", "pdf").rsplit("/", 1)[-1]
