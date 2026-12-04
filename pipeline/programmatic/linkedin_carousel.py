"""Build founder text and a swipeable, print-ready LinkedIn document."""

from __future__ import annotations

from html import escape
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from pipeline.programmatic.storyboard import channel_utm, cta_url

OBSIDIAN, INK, COBALT, EMBER = "#06070A", "#F4F6F9", "#3B7BFF", "#FF5A36"
SIZE = (540, 675)


def linkedin_copy(board: dict) -> list[dict]:
    voice = {beat["role"]: beat["voice"] for beat in board["beats"]}
    pages = [
        ("An operations check", "Can your team repeat the check?", "Start with one example from your team."),
        ("Set up the example", "Start with one sample", f'{voice["example"]} {voice["action"]}'),
        ("Run the check", "Leave one thing out", f'{voice["test"]} {voice["readback"]}'),
        ("Leave a record", "Make the result easy to find", voice["takeaway"]),
        ("Team Builder", "Give the next person a place to start",
         "Bring one workflow to the Utlyze Team Builder."),
    ]
    specs = (
        ("text", "founder-text", "\n\n".join((voice["tension"], voice["test"],
                                             voice["readback"], voice["takeaway"]))),
        ("document", "founder-carousel", "Save this checklist for your next workflow review. "
         "It gives you a sample to try, a failure to look for, and a result to record."),
    )
    entries = []
    for kind, variant, copy in specs:
        utm = channel_utm(board, "linkedin", variant, f"founder_{kind}")
        entries.append({
            "platform": "linkedin", "kind": kind, "utm": utm, "cta_url": cta_url(utm),
            "cta_placement": "first_comment", "content": f'{copy}\n\n{" ".join(board["hashtags"])}',
            "document_title": pages[0][1] if kind == "document" else None,
            "pages": pages if kind == "document" else [],
        })
    return entries


def write_carousel(post: dict, out: Path) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    html_path, pdf_path = out / "linkedin-carousel.html", out / "linkedin-carousel.pdf"
    url = escape(post["cta_url"], quote=True)
    pages = post["pages"]
    slides = []
    for i, (label, title, body) in enumerate(pages, 1):
        link = f'<a href="{url}">Open Team Builder</a>' if i == len(pages) else ""
        slides.append(
            f'<section id="slide-{i}" aria-label="Slide {i} of {len(pages)}">'
            f'<p class="label">{escape(label)}</p><h2>{escape(title)}</h2><p>{escape(body)}</p>{link}'
            f'<footer>#Utlyze <span>{i} / {len(pages)}</span></footer></section>'
        )
    html_path.write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{escape(post["document_title"])}</title><style>'
        f':root{{color-scheme:dark;background:{OBSIDIAN};color:{INK};font:1rem system-ui,sans-serif}}'
        'body{margin:0 auto;max-width:36rem;padding:1rem}'
        'nav{display:flex;gap:.8rem;margin-bottom:1rem}'
        f'a{{color:{COBALT};text-underline-offset:.25em}}'
        'main{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;gap:1rem}'
        'section{box-sizing:border-box;position:relative;display:flex;flex-direction:column;'
        'flex:0 0 100%;min-height:min(115vw,44rem);padding:clamp(1.5rem,7vw,3.5rem);'
        'scroll-snap-align:start;border:1px solid #303744}'
        f'.label{{color:{EMBER};font:700 .89rem monospace;text-transform:uppercase}}'
        'h2{font:700 clamp(1.85rem,8vw,3.8rem)/1.03 Georgia,serif;margin:16% 0 6%}'
        'p{max-width:29ch;line-height:1.5;margin:0 0 1rem}'
        'footer{display:flex;justify-content:space-between;margin-top:auto;padding-top:2rem}'
        '@media print{@page{size:540pt 675pt;margin:0}body{padding:0;max-width:none}'
        'nav{display:none}main{display:block;overflow:visible}section{break-after:page;height:675pt}'
        'section:last-child{break-after:auto}}'
        '</style></head><body><nav aria-label="Slides">'
        + "".join(f'<a href="#slide-{i}" aria-label="Slide {i}">{i}</a>' for i in range(1, len(pages) + 1))
        + "</nav><main>" + "".join(slides) + "</main></body></html>", encoding="utf-8",
    )

    pdf = canvas.Canvas(str(pdf_path), pagesize=SIZE, invariant=True)
    pdf.setTitle(post["document_title"])
    pdf.setAuthor("Utlyze")
    width, height = SIZE
    margin = 54

    def paragraph(text: str, top: int, *, font: str, size: int, leading: int) -> int:
        style = ParagraphStyle("slide", fontName=font, fontSize=size, leading=leading, textColor=HexColor(INK))
        block = Paragraph(escape(text), style)
        _, used = block.wrap(width - margin * 2, height)
        block.drawOn(pdf, margin, top - used)
        return int(top - used)

    for i, (label, title, body) in enumerate(pages, 1):
        pdf.setFillColor(HexColor(OBSIDIAN))
        pdf.rect(0, 0, width, height, fill=1, stroke=0)
        pdf.setFillColor(HexColor(COBALT))
        pdf.circle(margin + 5, height - 62, 5, fill=1, stroke=0)
        pdf.setFillColor(HexColor(EMBER))
        pdf.setFont("Courier-Bold", 12)
        pdf.drawString(margin + 20, height - 66, label.upper())
        cursor = paragraph(title, height - 172, font="Times-Bold", size=52, leading=54)
        cursor = paragraph(body, cursor - 24, font="Helvetica", size=23, leading=31)
        if i == len(pages):
            label = "Open Team Builder"
            pdf.setFillColor(HexColor(COBALT))
            pdf.setFont("Helvetica-Bold", 19)
            pdf.drawString(margin, cursor - 35, label)
            pdf.linkURL(post["cta_url"], (margin, cursor - 41, margin + 185, cursor - 14), relative=0)
        pdf.setStrokeColor(HexColor("#303744"))
        pdf.line(margin, 91, width - margin, 91)
        pdf.setFillColor(HexColor(INK))
        pdf.setFont("Courier-Bold", 12)
        pdf.drawString(margin, 63, "#Utlyze")
        pdf.drawRightString(width - margin, 63, f"{i} / {len(pages)}")
        pdf.showPage()
    pdf.save()
    return html_path, pdf_path
