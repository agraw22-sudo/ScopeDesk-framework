"""Measure status-rule classification only. No network or model required."""
import json
import platform
import time
import tracemalloc

from scopedesk.rules import compare


def main():
    url = "https://fixture.invalid/status"
    expected = {"observer":[200,304],"editor":[200,204],"guest":[401,403]}
    rules = [{"role":role,"url":url,"method":"GET","expected_status":codes}
             for role,codes in expected.items()]
    # Labels are fixed by the fixture author, independent of the comparator.
    cases = [("observer",304,False),("editor",204,False),("guest",401,False),
             ("guest",200,True),("observer",500,True),("editor",403,True)]
    cases *= 1000
    rows = [{"id":i,"role":r,"method":"GET","url":url,"status":s} for i,(r,s,_) in enumerate(cases)]
    tracemalloc.start()
    start = time.perf_counter()
    result = compare(rows,rules)
    elapsed = time.perf_counter()-start
    _,peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    predicted = [row["result"]=="Discrepancy" for row in result]
    truth = [case[2] for case in cases]
    fp = sum(p and not t for p,t in zip(predicted,truth))
    print(json.dumps({"python":platform.python_version(),"os":platform.system(),"distinct_cases":6,
        "rows":len(rows),"seconds":round(elapsed,6),"peak_traced_bytes_during_compare":peak,
        "status_rule_accuracy":sum(p==t for p,t in zip(predicted,truth))/len(rows),
        "status_rule_false_positive_rate":fp/truth.count(False)},indent=2))


if __name__ == "__main__":
    main()

