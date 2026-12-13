import html
import json
from pathlib import Path


def render(report, fmt):
    raw = json.dumps(report, ensure_ascii=False, indent=2)
    if fmt == "txt":
        return "\n\n".join(f"{k.upper()}\n{display(v)}" for k,v in report.items()) + "\n"
    if fmt == "csv":
        import csv
        from io import StringIO
        stream = StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(["field","value"])
        for k,v in report.items():
            value = display(v)
            writer.writerow([k, "'" + value if value.lstrip().startswith(("=","+","-","@")) else value])
        return stream.getvalue()
    if fmt == "json":
        return raw
    if fmt == "html":
        return ('<!doctype html><html lang="en"><meta charset="utf-8"><title>Research report</title>'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<style>body{max-width:76ch;margin:3em auto;font:16px system-ui;padding:1em}'
                'pre{white-space:pre-wrap;overflow-wrap:anywhere}h2{font-size:1.1em}</style>'
                + "".join(f"<section><h2>{html.escape(k.title())}</h2><pre>{html.escape(display(v))}</pre></section>"
                          for k,v in report.items()) + '</html>')
    if fmt != "md":
        raise ValueError("Choose .md, .json, .html, .pdf, .csv or .txt")
    return "\n\n".join("## " + k.title() + "\n\n" + "\n".join("    " + line for line in display(v).split("\n"))
                        for k,v in report.items()) + "\n"


def display(value):
    return (value or "(unspecified)") if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2)


def export(report, path):
    dest = Path(path)
    if dest.suffix.lower() == ".pdf":
        output = pdf_bytes(report)
        with dest.open("xb") as stream:
            stream.write(output)
        return
    content = render(report,dest.suffix[1:].lower())
    with dest.open("x",encoding="utf-8",newline="") as stream:
        stream.write(content)



def pdf_bytes(report):
    from io import BytesIO
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError as exc:
        raise ValueError("Install the full extra to export PDF") from exc
    stream = BytesIO()
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(stream, pagesize=A4, title=report["title"],
                                 leftMargin=48, rightMargin=48, topMargin=55, bottomMargin=55)
    story = [Paragraph(html.escape(report["title"]), styles["Title"])]
    for key, value in report.items():
        if key == "title":
            continue
        story.append(Paragraph(html.escape(key.title()), styles["Heading2"]))
        for line in display(value).splitlines():
            story.append(Paragraph(html.escape(line), styles["BodyText"]))
        story.append(Spacer(1, 5))

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.drawString(48, 28, "ScopeDesk  /  " + report["status"])
        canvas.drawRightString(A4[0] - 48, 28, str(doc.page))

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()
