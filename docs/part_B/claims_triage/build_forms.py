"""Build customer claim submission forms (one blank + one filled per test claim).

Run: uv run --with reportlab build_forms.py   (reads data/*.json, writes forms/*.pdf)
"""

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

ROOT = Path(__file__).parent
OUT = ROOT / "forms"
OUT.mkdir(exist_ok=True)

load = lambda n: json.loads((ROOT / "data" / f"{n}.json").read_text())
customers = {c["customer_id"]: c for c in load("customers")}
claims = load("test_claims")

INK, ACCENT, RULE, FILL = (colors.HexColor("#1f2933"), colors.HexColor("#1d4e89"),
                           colors.HexColor("#9aa5b1"), colors.HexColor("#1a3fa8"))
W, H = letter
M = 0.6 * inch

MODES = ["Air", "Rail", "Bus", "Cruise/Ferry", "Rental car"]
DOCS = [("carrier_delay_notice", "Carrier delay notice"), ("carrier_loss_report", "Carrier loss report"),
        ("receipts", "Receipts"), ("itinerary", "Itinerary"), ("carrier_notice", "Carrier notice"),
        ("booking_proof", "Booking proof"), ("cancellation_reason", "Cancellation reason (e.g. doctor's letter)"),
        ("police_report", "Police report"), ("medical_report", "Medical report"), ("medical_bills", "Medical bills")]

# Trip details the customer writes on the form (not used by the decision rules)
TRIPS = {
    "C-101": ("Chicago, USA", "Denver, USA", "SkyWays flight AB123"),
    "C-102": ("Zurich, Switzerland", "Milan, Italy", "EuroRail EC 317"),
    "C-103": ("Lisbon, Portugal", "Porto, Portugal", "Atlantic Coach Tours"),
    "C-104": ("Miami, USA", "Nassau, Bahamas", "BlueWave Cruises"),
    "C-105": ("London, UK", "Madrid, Spain", "SkyWays flight SW482"),
    "C-106": ("Phoenix, USA", "Sedona, USA", "DriveNow Rentals"),
    "C-107": ("Toronto, Canada", "Tokyo, Japan", "SkyWays flight SW90"),
    "C-108": ("Munich, Germany", "Vienna, Austria", "EuroRail RJ 62"),
    "C-109": ("Piraeus, Greece", "Santorini, Greece", "Aegean Link Ferries"),
    "C-110": ("Austin, USA", "Houston, USA", "MetroBus / Gulf Express"),
    "C-111": ("Mumbai, India", "Dubai, UAE", "SkyWays flight SW204"),
}


def label(c, x, y, text, size=7):
    c.setFont("Helvetica", size)
    c.setFillColor(colors.HexColor("#5b6670"))
    c.drawString(x, y, text)


def field(c, x, y, w, name, value=""):
    """A labelled line with the customer's entry written above it."""
    label(c, x, y + 15, name)
    c.setStrokeColor(RULE)
    c.setLineWidth(0.6)
    c.line(x, y, x + w, y)
    if value:
        c.setFont("Helvetica-Oblique", 10)
        c.setFillColor(FILL)
        c.drawString(x + 3, y + 3, value)


def checkbox(c, x, y, text, checked):
    c.setStrokeColor(INK)
    c.setLineWidth(0.7)
    c.rect(x, y, 8, 8)
    if checked:
        c.setStrokeColor(FILL)
        c.setLineWidth(1.4)
        c.line(x + 1.5, y + 4, x + 3.5, y + 1.5)
        c.line(x + 3.5, y + 1.5, x + 7, y + 7)
    c.setFont("Helvetica", 8.5)
    c.setFillColor(INK)
    c.drawString(x + 12, y + 1, text)


def section(c, y, n, text):
    c.setFillColor(ACCENT)
    c.rect(M, y, W - 2 * M, 15, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(M + 6, y + 4.5, f"{n}. {text}")
    return y - 32


def build(path, claim=None):
    cust = customers[claim["customer_id"]] if claim else None
    v = (lambda s: s) if claim else (lambda s: "")
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle(f"SafeJourney claim form {claim['claim_id'] if claim else '(blank)'}")

    # Header
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(M, H - M - 6, "SafeJourney Travel Insurance")
    c.setFont("Helvetica", 11)
    c.drawString(M, H - M - 22, "Claim Submission Form")
    c.setFont("Helvetica", 7.5)
    c.setFillColor(colors.HexColor("#5b6670"))
    c.drawRightString(W - M, H - M - 6, "Fictional company, for training use only")
    c.drawRightString(W - M, H - M - 18, "Submit within 90 days of the incident")
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(INK)
    c.drawRightString(W - M - 70, H - M - 34, "Claim reference:")
    c.setFont("Helvetica-Oblique", 10)
    c.setFillColor(FILL)
    c.drawString(W - M - 65, H - M - 34, v(claim["claim_id"]) if claim else "")

    col = (W - 2 * M - 20) / 2
    x2 = M + col + 20

    y = section(c, H - M - 62, 1, "Policyholder details")
    field(c, M, y, col, "Full name", v(cust["name"]) if cust else "")
    field(c, x2, y, col, "Customer ID", v(cust["customer_id"]) if cust else "")
    y -= 32
    field(c, M, y, col, "Email", v(cust["email"]) if cust else "")
    field(c, x2, y, col, "Phone", v(cust["phone"]) if cust else "")
    y -= 32
    field(c, M, y, col, "Policy number", v(claim["policy_id"]) if claim else "")
    field(c, x2, y, col, "Country of residence", v(cust["country"]) if cust else "")

    y = section(c, y - 28, 2, "Trip and incident")
    label(c, M, y + 12, "Mode of transport (tick one)")
    for i, m in enumerate(MODES):
        checkbox(c, M + i * 100, y - 4, m, bool(claim) and claim["transport_mode"] == m)
    y -= 36
    trip = TRIPS.get(claim["claim_id"], ("", "", "")) if claim else ("", "", "")
    field(c, M, y, col, "Travelling from", trip[0])
    field(c, x2, y, col, "Travelling to", trip[1])
    y -= 32
    field(c, M, y, col, "Carrier / operator / rental company", trip[2])
    third = (col - 10) / 2
    field(c, x2, y, third, "Date of incident (YYYY-MM-DD)", v(claim["incident_date"]) if claim else "")
    field(c, x2 + third + 10, y, third, "Date submitted (YYYY-MM-DD)", v(claim["filed_date"]) if claim else "")

    y = section(c, y - 28, 3, "What happened")
    label(c, M, y + 12, "Describe the incident in your own words: what happened, when, and what costs you had.")
    box_h = 92
    c.setStrokeColor(RULE)
    c.rect(M, y - box_h + 6, W - 2 * M, box_h)
    if claim:
        style = ParagraphStyle("d", fontName="Helvetica-Oblique", fontSize=10, leading=14, textColor=FILL)
        p = Paragraph(claim["description"], style)
        _, ph = p.wrap(W - 2 * M - 12, box_h)
        p.drawOn(c, M + 6, y + 6 - 6 - ph)
    y -= box_h + 22
    amt = f"{claim['amount_usd']:,}" if claim else ""
    field(c, M, y, col, "Total amount claimed (USD)", amt)

    y = section(c, y - 28, 4, "Supporting documents attached (tick all that apply)")
    attached = set(claim["documents"]) if claim else set()
    for i, (key, text) in enumerate(DOCS):
        cx = M + (i % 2) * (col + 20)
        cy = y + 6 - (i // 2) * 17
        checkbox(c, cx, cy, text, key in attached)
    y -= 5 * 17 + 12

    y = section(c, y, 5, "Declaration")
    c.setFont("Helvetica", 8)
    c.setFillColor(INK)
    c.drawString(M, y + 12, "I declare that the information on this form is true and complete. I understand that false "
                            "or misleading claims may be denied")
    c.drawString(M, y, "and reported. I authorise SafeJourney to contact carriers, doctors and other parties to verify this claim.")
    y -= 36
    field(c, M, y, col, "Signature", "")
    if cust:
        c.setFont("Times-Italic", 15)
        c.setFillColor(FILL)
        c.drawString(M + 6, y + 3, cust["name"])
    field(c, x2, y, col, "Date", v(claim["filed_date"]) if claim else "")

    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#5b6670"))
    c.drawString(M, M - 14, "For office use: Decision  [ ] Approve   [ ] Deny   [ ] Escalate      Reviewed by: ____________")
    c.save()


build(OUT / "claim_form_blank.pdf")
for cl in claims:
    build(OUT / f"claim_form_{cl['claim_id']}.pdf", cl)
print(f"wrote {len(claims) + 1} forms to forms/")
