"""Compare observed status codes with researcher-authored role rules, offline."""
from concurrent.futures import ThreadPoolExecutor

from .core import METHODS, label, require, route


def compare(evidence,rules,workers=1):
    require(isinstance(rules,list) and len(rules)<=1000,"Expected up to 1000 role rules")
    require(1 <= workers <= 8,"Choose 1-8 workers")
    indexed = {}
    for rule in rules:
        key = label(rule["role"]),rule["method"],route(rule["url"])
        codes = rule["expected_status"]
        require(key not in indexed and key[1] in METHODS and isinstance(codes,list) and codes
                and all(type(s) is int and 100<=s<=599 for s in codes),"Invalid or duplicated rule")
        indexed[key] = set(codes)

    def check(e):
        allowed = indexed.get((e["role"],e["method"],e["url"]))
        if allowed is None:
            result = "Unmapped"
        elif e["status"] in allowed:
            result = "Matches"
        else:
            result = "Discrepancy"
        return {"evidence":e["id"],"result":result,"observed":e["status"],"expected":sorted(allowed or ())}

    if workers == 1:
        return list(map(check,evidence))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(check,evidence))

