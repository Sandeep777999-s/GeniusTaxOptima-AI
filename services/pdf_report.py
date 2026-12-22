"""Professional PDF tax report generator using Python ReportLab.

Includes:
  - Project name, generation date, taxpayer name & financial year
  - Executive KPI summary strip (Gross Income, Old Tax, New Tax, Savings)
  - Side-by-side Old vs New Regime comparison table + vector bar chart
  - Detailed Deductions & Exemptions breakdown table (Old vs New allowed)
  - Slab-by-slab tax breakdown tables for both regimes
  - Actionable rule-based tax-saving recommendations
  - Optional AI explanation note (clearly separated from calculations)
  - Page footer with page numbering & official verification disclaimer
"""

from datetime import datetime
import html
from io import BytesIO
from typing import Any, Optional

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Brand palette matching the blue / white / light grey web dashboard
NAVY = colors.HexColor("#0F2942")
PRIMARY_BLUE = colors.HexColor("#1D4ED8")
SOFT_BLUE = colors.HexColor("#EFF6FF")
SLATE_GREY = colors.HexColor("#475569")
LIGHT_GREY = colors.HexColor("#F1F5F9")
BORDER_GREY = colors.HexColor("#CBD5E1")
SUCCESS_GREEN = colors.HexColor("#047857")
SUCCESS_BG = colors.HexColor("#ECFDF5")


def _esc(text: Any) -> str:
    """Safely escape user-supplied strings for ReportLab Paragraph XML markup."""
    return html.escape(str(text or ""), quote=False)


def _inr(value: float) -> str:
    """Format INR using 'Rs.' for guaranteed compatibility across built-in PDF fonts."""
    return f"Rs. {float(value):,.0f}"


def _draw_page_footer(canvas, doc) -> None:
    """Draw a subtle consistent footer and page number on every PDF page."""
    canvas.saveState()
    canvas.setStrokeColor(BORDER_GREY)
    canvas.setLineWidth(0.5)
    canvas.line(0.55 * inch, 0.48 * inch, A4[0] - 0.55 * inch, 0.48 * inch)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(SLATE_GREY)
    canvas.drawString(
        0.55 * inch,
        0.33 * inch,
        "AI-Powered Tax Planning and Optimisation System  |  Educational Report",
    )
    canvas.drawRightString(
        A4[0] - 0.55 * inch,
        0.33 * inch,
        f"Page {doc.page}",
    )
    canvas.restoreState()


def _build_comparison_chart(old_tax: float, new_tax: float) -> Drawing:
    """Create a vector bar chart comparing Old vs New Regime total tax."""
    drawing = Drawing(490, 175)
    drawing.add(
        String(
            245,
            158,
            "Annual Tax Liability Comparison (Rs.)",
            fontName="Helvetica-Bold",
            fontSize=10,
            fillColor=NAVY,
            textAnchor="middle",
        )
    )

    chart = VerticalBarChart()
    chart.x = 85
    chart.y = 30
    chart.width = 320
    chart.height = 112
    chart.data = [[old_tax, new_tax]]
    chart.categoryAxis.categoryNames = ["Old Tax Regime", "New Tax Regime"]
    chart.categoryAxis.labels.fontName = "Helvetica-Bold"
    chart.categoryAxis.labels.fontSize = 9
    chart.valueAxis.valueMin = 0
    max_val = max(old_tax, new_tax, 10000)
    chart.valueAxis.valueMax = max_val * 1.25
    chart.valueAxis.labels.fontSize = 8
    chart.bars[0].fillColor = PRIMARY_BLUE
    chart.barWidth = 48
    chart.strokeColor = None
    drawing.add(chart)
    return drawing


def generate_tax_pdf(
    user: dict[str, Any],
    calculation: dict[str, Any],
    latest_ai_note: Optional[dict[str, Any]] = None,
) -> BytesIO:
    """Generate a polished executive PDF tax report in memory as BytesIO."""
    buffer = BytesIO()
    generated_at = datetime.now().strftime("%d %b %Y, %I:%M %p")
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        topMargin=0.52 * inch,
        bottomMargin=0.62 * inch,
        title=f"Tax Report - {calculation['label']}",
        author="AI-Powered Tax Planning and Optimisation System",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=16.5,
        textColor=colors.white,
        spaceAfter=3,
    )
    subtitle_style = ParagraphStyle(
        "DocSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.8,
        textColor=colors.HexColor("#DBEAFE"),
        leading=12,
    )
    kpi_label_style = ParagraphStyle(
        "KpiLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.2,
        textColor=SLATE_GREY,
        spaceAfter=2,
    )
    kpi_value_style = ParagraphStyle(
        "KpiValue",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=NAVY,
    )
    h2_style = ParagraphStyle(
        "SectionH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        textColor=NAVY,
        spaceBefore=12,
        spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "BodyTextCustom",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.8,
        textColor=SLATE_GREY,
        leading=12.5,
    )
    cell_style = ParagraphStyle(
        "CellText",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.8,
        textColor=SLATE_GREY,
        leading=10,
    )
    small_style = ParagraphStyle(
        "SmallDisclaimer",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=7.3,
        textColor=SLATE_GREY,
        leading=10,
    )

    res = calculation["results"]
    old_r = res["old_regime"]
    new_r = res["new_regime"]
    recs = calculation.get("recommendations", [])
    content_width = A4[0] - 1.1 * inch

    elements = []

    # 1. Header Banner (Project Name, Taxpayer, FY, Generation Date)
    header_table = Table(
        [
            [Paragraph("AI-Powered Tax Planning and Optimisation System", title_style)],
            [
                Paragraph(
                    f"<b>Taxpayer:</b> {_esc(user['full_name'])} ({_esc(user['email'])}) &nbsp;|&nbsp; "
                    f"<b>Financial Year:</b> {_esc(res['display_name'])}<br/>"
                    f"<b>Plan:</b> {_esc(calculation['label'])} &nbsp;|&nbsp; "
                    f"<b>Generated On:</b> {generated_at}",
                    subtitle_style,
                )
            ],
        ],
        colWidths=[content_width],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 15),
                ("RIGHTPADDING", (0, 0), (-1, -1), 15),
                ("TOPPADDING", (0, 0), (0, 0), 13),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 11),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 10))

    # 2. Executive KPI Summary Strip
    col_w = content_width / 4.0
    kpi_table = Table(
        [
            [
                Paragraph("GROSS ANNUAL INCOME", kpi_label_style),
                Paragraph("OLD REGIME TAX", kpi_label_style),
                Paragraph("NEW REGIME TAX", kpi_label_style),
                Paragraph("RECOMMENDED / SAVINGS", kpi_label_style),
            ],
            [
                Paragraph(_inr(res["gross_total_income"]), kpi_value_style),
                Paragraph(_inr(old_r["total_tax"]), kpi_value_style),
                Paragraph(_inr(new_r["total_tax"]), kpi_value_style),
                Paragraph(
                    f"<font color='#047857'>{_esc(res['recommended_regime'])}</font><br/>"
                    f"<font size='8' color='#047857'>Save {_inr(res['tax_savings'])}</font>",
                    kpi_value_style,
                ),
            ],
        ],
        colWidths=[col_w, col_w, col_w, col_w],
    )
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (2, -1), LIGHT_GREY),
                ("BACKGROUND", (3, 0), (3, -1), SUCCESS_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GREY),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER_GREY),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    elements.append(kpi_table)
    elements.append(Spacer(1, 8))

    # 3. Old vs New Regime Comparison Table
    elements.append(Paragraph("1. Old vs New Tax Regime Comparison", h2_style))
    comp_rows = [
        ["Component", "Old Tax Regime", "New Tax Regime"],
        ["Gross Annual Income", _inr(old_r["gross_total_income"]), _inr(new_r["gross_total_income"])],
        ["Less: Standard Deduction", _inr(old_r["standard_deduction"]), _inr(new_r["standard_deduction"])],
        ["Less: HRA & Professional Tax Exemptions", _inr(old_r["salary_exemptions"]), _inr(new_r["salary_exemptions"])],
        ["Less: Chapter VI-A & Sec 24(b) Deductions", _inr(old_r["chapter_via_deductions"]), _inr(new_r["chapter_via_deductions"])],
        ["Net Taxable Income (Sec 288A rounded)", _inr(old_r["taxable_income"]), _inr(new_r["taxable_income"])],
        ["Progressive Tax on Slabs", _inr(old_r["slab_tax"]), _inr(new_r["slab_tax"])],
        ["Less: Section 87A Rebate", _inr(old_r["rebate_87a"]), _inr(new_r["rebate_87a"])],
        ["Less: Marginal Relief (87A threshold)", _inr(old_r["rebate_marginal_relief"]), _inr(new_r["rebate_marginal_relief"])],
        ["Surcharge (after marginal relief)", _inr(old_r["surcharge"]), _inr(new_r["surcharge"])],
        [f"Health & Education Cess ({old_r['cess_rate_pct']}%)", _inr(old_r["cess"]), _inr(new_r["cess"])],
        ["Total Annual Tax Payable (Sec 288B)", _inr(old_r["total_tax"]), _inr(new_r["total_tax"])],
        ["Monthly Tax / Effective Rate", f"{_inr(old_r['monthly_tax'])} ({old_r['effective_tax_rate']}%)", f"{_inr(new_r['monthly_tax'])} ({new_r['effective_tax_rate']}%)"],
        ["Net Annual Take-Home Income", _inr(old_r["net_income_after_tax"]), _inr(new_r["net_income_after_tax"])],
    ]
    comp_table = Table(comp_rows, colWidths=[content_width * 0.50, content_width * 0.25, content_width * 0.25])
    comp_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_BLUE),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.6),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, LIGHT_GREY]),
                ("BACKGROUND", (0, 11), (-1, 11), SOFT_BLUE),
                ("FONTNAME", (0, 11), (-1, 11), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.45, BORDER_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    elements.append(comp_table)
    elements.append(Spacer(1, 8))
    elements.append(_build_comparison_chart(old_r["total_tax"], new_r["total_tax"]))

    # 4. Detailed Deductions & Exemptions Table
    elements.append(Paragraph("2. Deductions & Exemptions Breakdown", h2_style))
    ded_rows = [["Section / Exemption", "Old Claimed", "Old Allowed", "New Allowed"]]
    ded_rows.append(["Standard Deduction", _inr(old_r["standard_deduction"]), _inr(old_r["standard_deduction"]), _inr(new_r["standard_deduction"])])
    if old_r.get("hra_details", {}).get("exemption", 0) > 0:
        hra = old_r["hra_details"]
        ded_rows.append(["HRA Exemption (Sec 10(13A))", _inr(hra["actual_hra"]), _inr(hra["exemption"]), _inr(0)])
    if old_r.get("professional_tax", 0) > 0:
        ded_rows.append(["Professional Tax (Sec 16(iii))", _inr(old_r["professional_tax"]), _inr(old_r["professional_tax"]), _inr(0)])

    new_ded_map = {}
    for item in new_r.get("deduction_items", []):
        key = item["section"].split("(")[0].strip()
        new_ded_map[key] = item["allowed"]

    for item in old_r.get("deduction_items", []):
        if item["claimed"] > 0 or item["allowed"] > 0:
            key = item["section"].split("(")[0].strip()
            new_allowed = new_ded_map.get(key, 0.0) if "80CCD(2)" in item["section"] else 0.0
            ded_rows.append(
                [
                    item["section"],
                    _inr(item["claimed"]),
                    _inr(item["allowed"]),
                    _inr(new_allowed),
                ]
            )
    ded_rows.append(["Total Deductions & Exemptions", "-", _inr(old_r["total_deductions"]), _inr(new_r["total_deductions"])])

    ded_table = Table(ded_rows, colWidths=[content_width * 0.46, content_width * 0.18, content_width * 0.18, content_width * 0.18])
    ded_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.2),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, LIGHT_GREY]),
                ("BACKGROUND", (0, -1), (-1, -1), SOFT_BLUE),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GREY),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(ded_table)

    # 5. Slab-by-Slab Breakdown Tables
    elements.append(Paragraph("3. Progressive Slab-by-Slab Tax Breakdown", h2_style))
    for regime_obj in (old_r, new_r):
        slab_rows = [["Income Slab", "Rate", "Taxable in Slab", "Tax"]]
        for row in regime_obj["slab_breakdown"]:
            slab_rows.append(
                [
                    row["label"].replace("₹", "Rs. "),
                    f"{row['rate_pct']}%",
                    _inr(row["taxable_amount"]),
                    _inr(row["tax"]),
                ]
            )
        st = Table(slab_rows, colWidths=[content_width * 0.40, content_width * 0.12, content_width * 0.24, content_width * 0.24])
        st.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_BLUE),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_GREY]),
                    ("GRID", (0, 0), (-1, -1), 0.35, BORDER_GREY),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.8),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        elements.append(
            KeepTogether(
                [
                    Paragraph(f"<b>{_esc(regime_obj['label'])}</b>", body_style),
                    Spacer(1, 3),
                    st,
                    Spacer(1, 8),
                ]
            )
        )

    # 6. Actionable Tax-Saving Recommendations
    elements.append(Paragraph("4. Potential Tax-Saving Recommendations", h2_style))
    if recs:
        rec_rows = [["Section", "Recommendation", "Scope", "Est. Saved"]]
        for rec in recs[:6]:
            desc = _esc(rec["description"].replace("₹", "Rs. "))
            title = _esc(rec["title"])
            rec_rows.append(
                [
                    _esc(rec["section"]),
                    Paragraph(f"<b>{title}</b><br/>{desc}", cell_style),
                    _esc(rec["regime_scope"]),
                    _inr(rec["estimated_tax_saved"]),
                ]
            )
        rt = Table(rec_rows, colWidths=[content_width * 0.16, content_width * 0.52, content_width * 0.17, content_width * 0.15])
        rt.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.9),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (3, 1), (3, -1), "RIGHT"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_GREY]),
                    ("GRID", (0, 0), (-1, -1), 0.35, BORDER_GREY),
                    ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ]
            )
        )
        elements.append(rt)
    else:
        elements.append(Paragraph("No additional unused deduction recommendations triggered.", body_style))

    # 7. Optional AI Explanation Summary (strictly separated from calculations)
    if latest_ai_note:
        safe_answer = _esc(latest_ai_note["answer"].replace("₹", "Rs. ")).replace("\n", "<br/>")
        elements.append(
            KeepTogether(
                [
                    Paragraph("5. AI Explanation Assistant Note (Informational Only)", h2_style),
                    Paragraph(
                        f"<i>Source: {_esc(latest_ai_note['provider'])}</i><br/>{safe_answer}",
                        body_style,
                    ),
                ]
            )
        )

    elements.append(Spacer(1, 14))
    elements.append(
        Paragraph(
            "Disclaimer: This report is generated by the AI-Powered Tax Planning and Optimisation System "
            "using configurable Income Tax Department slab rules for standard slab-rate income. "
            "Special-rate incomes (e.g., capital gains u/s 111A/112A, lottery, or crypto) are excluded. "
            "Always verify final filings on https://www.incometax.gov.in or consult a Chartered Accountant.",
            small_style,
        )
    )

    doc.build(elements, onFirstPage=_draw_page_footer, onLaterPages=_draw_page_footer)
    buffer.seek(0)
    return buffer
