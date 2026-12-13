"""Narrow metadata profiles. No file references or embedded content are followed."""
import csv
import io
import json
import re
from .core import require

EXTENSIONS = (".xml",".json",".csv",".sarif",".md",".pdf")
COLUMNS = ["rule","title","asset","severity"]


def clean(value):
    if re.search(r"(?i)authorization\b|bearer\s|cookie\b|password\b|secret\b|token\b|api[-_ ]?key|"
                 r"\S+@\S+|(?:gh[pousr]_|sk-)[\w-]{8,}|-----BEGIN",value):
        return "[redacted]"
    return value


def rows(raw):
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
        require(next(reader,None)==COLUMNS,"Expected rule,title,asset,severity")
        for row in reader:
            require(len(row)==4,"Invalid CSV row")
            yield ("CSV",*row)
    except csv.Error as exc:
        raise ValueError("Malformed CSV") from exc


def text_records(text,source):
    # One labelled block per summary, including extracted text from a PDF.
    text = text.replace("\r\n","\n").replace("\r","\n")
    found = False
    for block in re.split(r"(?im)^[ \t]*(?:#{1,2}[ \t]+)?ScopeDesk Report[ \t]*$",text)[1:]:
        fields = {}
        for line in block.strip().splitlines():
            key,sep,value = line.partition(":")
            key = key.strip().lower()
            require(sep and key in COLUMNS and key not in fields and value.strip(),"Invalid summary field")
            fields[key] = value.strip()
        require(set(fields)==set(COLUMNS),"Incomplete report block")
        found = True
        yield (source,*(fields[k] for k in COLUMNS))
    require(found,"Expected a ScopeDesk Report heading")


def pdf(raw):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("Install the full extra for PDF") from exc
    try:
        require(len(raw)<=2000000,"PDF too large")
        reader = PdfReader(io.BytesIO(raw),strict=True)
        require(not reader.is_encrypted and 0<len(reader.pages)<=20,"Unsupported PDF")
        for page in reader.pages:
            text = page.extract_text()
            require(len(text)<=50000,"Page too large")
            yield from text_records(text,"PDF")
    except Exception as exc:
        raise ValueError("Use a trusted, unencrypted text PDF with labelled report blocks") from exc


def structured(raw):
    data = json.loads(raw)
    require(isinstance(data,dict),"Expected a JSON object")
    if data.get("version")=="2.1.0" and isinstance(data.get("runs"),list):
        for run in data["runs"]:
            for result in run["results"]:
                level = {"note":"Information","warning":"Medium","error":"High"}.get(result.get("level"))
                for location in result["locations"]:
                    yield ("SARIF",result["ruleId"],result["message"]["text"],
                           location["physicalLocation"]["artifactLocation"]["uri"],level)
    elif data.get("bomFormat")=="CycloneDX":
        require(data.get("specVersion") in ("1.4","1.5","1.6","1.7") and
                isinstance(data.get("vulnerabilities"),list),"Expected CycloneDX with vulnerability summaries")
        for item in data["vulnerabilities"]:
            ratings = item.get("ratings",[])
            level = ratings[0].get("severity","Unknown").title() if ratings else "Unknown"
            for target in item["affects"]:
                yield ("CycloneDX",item["id"],item.get("description",item["id"]),target["ref"],level)
    elif data.get("format")=="scopedesk-summary-1":
        require(isinstance(data.get("records"),list),"Expected records")
        for record in data["records"]:
            require(isinstance(record,dict) and set(record)==set(COLUMNS),"Invalid summary")
            yield ("JSON",*(record[k] for k in COLUMNS))
    else:
        from .inbox import zap_records
        yield from zap_records(raw)
