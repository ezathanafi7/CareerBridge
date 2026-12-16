"""PDF helpers: read the text of an uploaded resume, and build a simple ATS-friendly PDF."""
import io
import logging
import re

logger = logging.getLogger(__name__)

# Bullet symbols that PDFs from Word, Google Docs or Canva often contain; they are turned into "- ".
BULLET_RE = re.compile(r"^[\u2022\u25cf\u25aa\u25a0\u2023\u2043\u2219\u00b7\uf0b7\uf0a7\uf076\u27a2\u2013\x7f*]\s*")


def extract_pdf_text(file):
    """Return the text of a PDF ('' if it has none, e.g. a scanned image). REQ_F088."""
    from pypdf import PdfReader

    try:
        file.seek(0)
        reader = PdfReader(file)
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:  # a broken or encrypted PDF: treat it as "no text"
        logger.warning("Could not read text from an uploaded PDF", exc_info=True)
        text = ""
    finally:
        file.seek(0)
    # Tidy spaces but keep line breaks, which matter for headings
    lines = [BULLET_RE.sub("- ", " ".join(line.split())) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def build_resume_pdf(title, text):
    """An ATS-friendly PDF: one column, standard headings, no tables or graphics (REQ_F098, REQ_F104).

    Lines written in CAPITALS (e.g. "EXPERIENCE") are printed as headings.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    from xml.sax.saxutils import escape

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm)
    styles = getSampleStyleSheet()
    bullet_style = ParagraphStyle("Bullet", parent=styles["Normal"], leftIndent=12, firstLineIndent=-8)
    story = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            story.append(Spacer(1, 6))
        elif line.isupper() and len(line) < 40:
            story.append(Paragraph(escape(line), styles["Heading3"]))
        elif line.startswith(("- ", "* ", "• ")):
            # A plain hyphen: the safest bullet for applicant tracking systems to read back
            story.append(Paragraph("- " + escape(line[2:]), bullet_style))
        else:
            story.append(Paragraph(escape(line), styles["Normal"]))
    doc.build(story)
    return buffer.getvalue()
