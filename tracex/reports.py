"""Export only retained evidence. Each format includes uncertainty and coverage."""
import csv
import io
import json
import os
import tempfile
import textwrap
from pathlib import Path
from urllib.parse import urlencode


def linkedin_people_search(report):
    ident = report["identifier"]
    if ident["kind"] == "name" and any(op["provider"] == "linkedin-search" for op in report["operations"]):
        return "https://www.linkedin.com/search/results/people/?" + urlencode({"keywords": ident["masked"]})


def name_search_notes(report):
    if report["identifier"]["kind"] != "name":
        return []
    queried = set(report.get("queried_providers", []))
    outcomes = {}
    missing = set()
    for op in report["operations"]:
        pid = op["provider"]
        if pid in queried:
            outcomes.setdefault(pid, set()).add(op["outcome"])
        if op.get("error_category") == "MISSING_CREDENTIALS":
            missing.add(pid)
    negatives = sorted(pid for pid, result in outcomes.items() if result == {"NOT_FOUND"})
    notes = []
    if negatives:
        notes.append("Completed searches with no match in the inspected records: " + ", ".join(negatives) + ".")
    if missing:
        notes.append("Skipped for missing credentials: " + ", ".join(sorted(missing)) + ". Run tracex configure --list for setup.")
    if any(op["provider"] == "linkedin" for op in report["operations"]):
        notes.append("LinkedIn compares the display name of the member who authorized the connection.")
    if "linkedin-search" in missing:
        notes.append("Run tracex configure linkedin-search to enable automatic public LinkedIn profile search by name.")
    if not report["profiles"] and set(report.get("incompatible_providers", [])).intersection({"instagram", "tiktok-public"}):
        notes.append("If you know the public account handle, use --username to run compatible handle lookups. A display name alone cannot establish account ownership.")
    return notes


def records(report):
    yield "case", {k:v for k,v in report.items() if k not in ("profiles","operations","evidence")}
    for collection in ("operations","profiles","evidence"):
        for value in report[collection]:
            yield collection, value


def export(report, fmt):
    if fmt == "json":
        return (json.dumps(report,ensure_ascii=False,indent=2)+"\n").encode(), "application/json"
    if fmt == "csv":
        buf = io.StringIO(newline="")
        writer = csv.writer(buf)
        writer.writerow(["record_type","case_id","provider","outcome_or_association","source","collected_at","details_json"])
        for kind, data in records(report):
            cells = [kind,report["id"],data.get("provider",""),data.get("outcome",data.get("association","")),
                     data.get("source",data.get("url","")),data.get("collected_at",""),
                     json.dumps(data,ensure_ascii=False,sort_keys=True)]
            writer.writerow([("'"+v) if v.lstrip().startswith(("=","+","-","@")) else v for v in cells])
        return buf.getvalue().encode(), "text/csv"
    if fmt == "html":
        from .html_report import render
        return render(report).encode("utf-8"), "text/html"
    if fmt == "pdf":
        return _pdf(report), "application/pdf"
    raise ValueError("Choose json, csv, pdf or html.")


def _pdf(report):
    try:
        import cairo
    except ImportError:
        return _plain_pdf(report)
    out = io.BytesIO()
    surface = cairo.PDFSurface(out, 595, 842)
    canvas = cairo.Context(surface)
    surface.set_metadata(cairo.PDF_METADATA_TITLE, "TraceX investigation "+report["case_ref"])
    y = 0

    def header():
        canvas.set_source_rgb(.1,.16,.22)
        canvas.select_font_face("DejaVu Sans")
        canvas.set_font_size(16)
        canvas.move_to(38,38)
        canvas.show_text("TraceX  /  "+report["case_ref"])
        canvas.set_font_size(9)
        return 62

    y = header()
    for section, row in records(report):
        for label, value in [("Record",section),*row.items()]:
            if isinstance(value,(dict,list)):
                value = json.dumps(value,ensure_ascii=False,sort_keys=True)
            line = f"{label.replace('_',' ')}: {value}"
            for piece in textwrap.wrap(line,width=87) or [""]:
                if y > 805:
                    canvas.show_page()
                    y = header()
                canvas.move_to(38,y)
                canvas.show_text(piece.replace("\0"," "))
                y += 13
        y += 8
    surface.finish()
    return out.getvalue()


def _plain_pdf(report):
    """Portable text PDF for installations without Cairo. Escape non-ASCII losslessly."""
    lines = []
    for section, row in records(report):
        lines.append(section.upper())
        for label, value in row.items():
            text = json.dumps(value, ensure_ascii=True) if not isinstance(value, str) else ascii(value)[1:-1]
            lines.extend(textwrap.wrap(f"{label}: {text}", width=92))
        lines.append("")

    objects = []
    def add(body):
        objects.append(body)
        return len(objects)

    add(b"<< /Type /Catalog /Pages 2 0 R >>")
    add(b"")  # The pages tree is completed once all page IDs are known.
    add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    pages = []
    for first in range(0, len(lines), 55):
        content = bytearray(b"BT /F1 9 Tf 13 TL 40 800 Td\n")
        for line in ["TraceX | " + report["case_ref"], "", *lines[first:first + 55]]:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            content.extend(b"(" + escaped.encode("ascii") + b") Tj T*\n")
        content.extend(b"ET")
        stream = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        pages.append(add(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                         b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % stream))
    kids = b" ".join(b"%d 0 R" % page for page in pages)
    objects[1] = b"<< /Type /Pages /Count %d /Kids [" % len(pages) + kids + b"] >>"
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, body in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    start = len(output)
    output.extend(b"xref\n0 %d\n0000000000 65535 f \n" % len(offsets))
    for offset in offsets[1:]:
        output.extend(b"%010d 00000 n \n" % offset)
    output.extend(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(offsets), start))
    return bytes(output)


def save(report, filename):
    path = Path(filename)
    payload, _ = export(report,path.suffix.lower().lstrip("."))
    write_private(path, payload)


def write_private(path, payload):
    # Publish the complete file atomically without overwriting prior evidence.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".tracex-", delete=False) as f:
        temp = f.name
        try:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
            os.link(temp, path)
        finally:
            os.unlink(temp)
