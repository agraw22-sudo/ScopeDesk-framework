import html
import json
from pathlib import Path


def render(report, fmt):
    raw = json.dumps(report, ensure_ascii=False, indent=2)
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
        raise ValueError("Choose .md, .json or .html")
    return "\n\n".join("## " + k.title() + "\n\n" + "\n".join("    " + line for line in display(v).split("\n"))
                        for k,v in report.items()) + "\n"


def display(value):
    return (value or "(unspecified)") if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2)


def export(report, path):
    dest = Path(path)
    content = render(report,dest.suffix[1:].lower())
    with dest.open("x",encoding="utf-8") as stream:
        stream.write(content)

