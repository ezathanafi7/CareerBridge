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


# "Software Developer Intern | Jun - Aug 2025": the part after the last | is printed on the right as the date
DATED_LINE_RE = re.compile(r"^(?P<title>.+?)\s*\|\s*(?P<date>[^|]*(?:\d{4}|[Pp]resent)[^|]*)$")
ENTRY_SECTIONS = ("EXPERIENCE", "PROJECT", "EDUCATION", "ACTIVIT", "VOLUNTEER")


# Words that section headings are made of. A line in capitals is a heading only if all its words are in this list,
# so names written in capitals (a school, a company, a diploma) are printed as normal text.
HEADING_WORDS = set("""
    CONTACT DETAILS INFORMATION INFO PERSONAL SUMMARY PROFILE ABOUT ME OBJECTIVE CAREER PROFESSIONAL MY AND OF
    SKILL SKILLS TECHNICAL SOFT KEY CORE TOOLS EXPERTISE KNOWLEDGE COMPETENCIES STRENGTH STRENGTHS
    WORK WORKING EXPERIENCE EXPERIENCES EMPLOYMENT HISTORY INTERNSHIP INTERNSHIPS INDUSTRIAL TRAINING
    PROJECT PROJECTS ACADEMIC EDUCATION EDUCATIONAL BACKGROUND QUALIFICATION QUALIFICATIONS RELEVANT COURSES COURSEWORK
    ACTIVITY ACTIVITIES EXTRACURRICULAR EXTRA COCURRICULAR CO CURRICULAR CURRICULUM LEADERSHIP INVOLVEMENT VOLUNTEER
    VOLUNTEERING CERTIFICATE CERTIFICATES CERTIFICATION CERTIFICATIONS LICENCES LICENSES AWARD AWARDS ACHIEVEMENT
    ACHIEVEMENTS HONOURS HONORS PUBLICATIONS LANGUAGE LANGUAGES INTERESTS HOBBIES REFERENCE REFERENCES
    ADDITIONAL OTHER
""".split())


def is_resume_heading(line):
    """'WORK EXPERIENCE' is a heading; 'SMK TENGKU AMPUAN INTAN' and 'CGPA 3.52 / 4.00' are not."""
    words = re.findall(r"[^\s&/,:-]+", line)
    return line.isupper() and bool(words) and all(word in HEADING_WORDS for word in words)


# Section names that are accepted in any letter case ("Education", "education:", "**Education**")
SECTION_NAMES = {
    "CONTACT", "CONTACT DETAILS", "CONTACT INFORMATION", "SUMMARY", "PROFESSIONAL SUMMARY", "CAREER SUMMARY", "PROFILE",
    "OBJECTIVE", "CAREER OBJECTIVE", "SKILLS", "TECHNICAL SKILLS", "KEY SKILLS", "SOFT SKILLS", "EXPERIENCE",
    "WORK EXPERIENCE", "PROFESSIONAL EXPERIENCE", "EMPLOYMENT HISTORY", "PROJECTS", "ACADEMIC PROJECTS", "EDUCATION",
    "ACTIVITIES", "EXTRACURRICULAR ACTIVITIES", "CO-CURRICULAR ACTIVITIES", "CERTIFICATIONS", "CERTIFICATES", "AWARDS",
    "ACHIEVEMENTS", "LANGUAGES", "REFERENCES", "REFERENCE", "INTERESTS", "HOBBIES",
}


def tidy_headings(text):
    """Write section headings in capitals, whatever the AI or the user typed, so they are always recognised."""
    lines = []
    for line in text.splitlines():
        name = line.strip().strip("#*_ ").rstrip(":").strip("*_ ").upper()
        lines.append(name if name in SECTION_NAMES else line)
    return "\n".join(lines)


def build_resume_pdf(title, text):
    """An ATS-friendly PDF: one column, standard headings, no tables or graphics (REQ_F098, REQ_F104).

    How the plain text is printed:
      CONTACT (first section)   -> the name in large letters, the other details on one line under it
      KNOWN HEADING, IN CAPITALS -> section heading with a thin line under it
      Title | Jun - Aug 2025    -> bold title with the date on the right
      - text                    -> bullet point
      Languages: Python, SQL    -> bold label (Skills section only)
    """
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Flowable, HRFlowable, Paragraph, SimpleDocTemplate, Spacer
    from xml.sax.saxutils import escape

    accent, dark, grey = HexColor("#155866"), HexColor("#1C1C1C"), HexColor("#555555")
    body = ParagraphStyle("Body", fontName="Helvetica", fontSize=9.3, leading=12.2, textColor=dark)
    name_style = ParagraphStyle("Name", parent=body, fontName="Helvetica-Bold", fontSize=19, leading=24)
    contact_style = ParagraphStyle("Contact", parent=body, fontSize=8.4, textColor=grey)
    heading_style = ParagraphStyle("Heading", parent=body, fontName="Helvetica-Bold", fontSize=10.5, leading=12.5,
                                   textColor=accent, spaceBefore=6, keepWithNext=1)
    entry_style = ParagraphStyle("Entry", parent=body, fontName="Helvetica-Bold", fontSize=10, keepWithNext=1)
    bullet_style = ParagraphStyle("Bullet", parent=body, leftIndent=12, bulletIndent=2)

    class DatedLine(Flowable):
        """A bold title on the left and its date on the right, on the same line of text."""
        keepWithNext = 1

        def __init__(self, left, date):
            super().__init__()
            self.left, self.date = Paragraph(escape(left), entry_style), date

        def wrap(self, width, height):
            self.width = width
            _, self.height = self.left.wrap(width - stringWidth(self.date, "Helvetica", 9) - 10, height)
            return width, self.height

        def draw(self):
            self.left.drawOn(self.canv, 0, 0)
            self.canv.setFont("Helvetica", 9)
            self.canv.setFillColor(grey)
            self.canv.drawRightString(self.width, self.height - 10, self.date)

    lines = [line.strip() for line in tidy_headings(text).splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    story, section, new_entry = [], "", False

    if lines and lines[0] == "CONTACT":
        end = next((i for i, line in enumerate(lines[1:], 1) if is_resume_heading(line)), len(lines))
        contact = [line for line in lines[1:end] if line]
        if contact:
            story.append(Paragraph(escape(contact[0]), name_style))
            story.append(Paragraph(escape(" | ".join(contact[1:])), contact_style))
        lines = lines[end:]

    for line in lines:
        dated = DATED_LINE_RE.match(line)
        if not line:
            if story and not isinstance(story[-1], Spacer):
                story.append(Spacer(1, 3))
            new_entry = True
        elif is_resume_heading(line):
            section, new_entry = line, True
            story.append(Paragraph(escape(line), heading_style))
            rule = HRFlowable(width="100%", thickness=0.6, color=accent, spaceBefore=1, spaceAfter=3)
            rule.keepWithNext = 1
            story.append(rule)
        elif line.startswith(("- ", "* ", "\u2022 ")):
            story.append(Paragraph(escape(line[2:]), bullet_style, bulletText="\u2022"))
            new_entry = False
        elif dated:
            story.append(DatedLine(dated["title"], dated["date"].strip()))
            new_entry = False
        elif new_entry and any(word in section for word in ENTRY_SECTIONS):
            story.append(Paragraph(escape(line), entry_style))
            new_entry = False
        else:
            label, colon, rest = line.partition(":")
            if "SKILL" in section and colon and rest and len(label) < 35:
                story.append(Paragraph(f"<b>{escape(label)}:</b>{escape(rest)}", body))
            else:
                story.append(Paragraph(escape(line), body))
            new_entry = False

    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=title, leftMargin=1.8 * cm, rightMargin=1.8 * cm,
                      topMargin=1.3 * cm, bottomMargin=1.2 * cm).build(story or [Spacer(1, 1)])
    return buffer.getvalue()
