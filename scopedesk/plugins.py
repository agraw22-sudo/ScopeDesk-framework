"""Trusted installed Python plugins receive a JSON-compatible snapshot."""
from importlib.metadata import entry_points


def status_review(report):
    groups = {}
    for e in report["evidence"]:
        groups.setdefault((e["method"],e["url"]),[]).append((e["id"],e["role"],e["status"]))
    return [{"method":method,"asset":url,"observations":observations,
             "different_statuses":len({s for _,_,s in observations}) > 1}
            for (method,url),observations in groups.items()]


def available():
    return {p.name:p for p in entry_points(group="scopedesk.review") if p.name!="status"}


def run(name,report):
    if name == "status":
        return status_review(report)
    return available()[name].load()(report)

