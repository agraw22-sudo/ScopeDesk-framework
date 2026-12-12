"""Provider-reported counts, local pricing and human feedback."""
import math
from .core import require


class Reply(str):
    def __new__(cls, text, usage):
        obj = super().__new__(cls, text)
        usage = usage if isinstance(usage, dict) else {}
        def count(key, alt):
            n = usage.get(key, usage.get(alt))
            return n if type(n) is int and 0 <= n < 2**63 else None
        obj.tokens = count("prompt_tokens","input_tokens"), count("completion_tokens","output_tokens")
        return obj


def prices(w, config, incoming, outgoing):
    require(all(math.isfinite(v) and 0 <= v <= 1e6 for v in (incoming,outgoing)), "Invalid USD rate")
    rates = w.config("prices", {})
    rates[config["provider"] + "/" + config["model"]] = [incoming, outgoing]
    w.setting("prices", rates)


def record(w, config, reply, task, elapsed, fallbacks):
    provider, model = config["provider"], config["model"]
    counts = getattr(reply, "tokens", (None,None))
    rates = w.config("prices", {}).get(provider + "/" + model)
    cost = None if not rates or None in counts else sum(a*b for a,b in zip(rates,counts))/1e6
    with w.db:
        return w.db.execute("""INSERT INTO ai_runs(provider,model,task,elapsed_ms,prompt_tokens,
            completion_tokens,cost_usd,fallbacks) VALUES(?,?,?,?,?,?,?,?)""",
            (provider,model,task,round(elapsed*1000),*counts,cost,fallbacks)).lastrowid


def rate(w, key, confidence, verdict):
    require(0 <= confidence <= 100 and verdict in ("yes","no"), "Use 0–100 and yes or no")
    with w.db:
        result = w.db.execute("UPDATE ai_runs SET confidence=?,rating=? WHERE id=?",
                              (confidence,int(verdict=="yes"),key))
        require(result.rowcount, "Unknown run")


def comparison(w):
    return [dict(r) for r in w.db.execute("""SELECT provider, model, task, count(*) AS replies,
        round(avg(elapsed_ms)) AS mean_route_ms, sum(fallbacks) AS earlier_failures,
        sum(prompt_tokens) AS known_input, sum(completion_tokens) AS known_output,
        count(cost_usd) AS priced_replies, sum(cost_usd) AS estimated_usd,
        count(rating) AS reviewed, avg(rating) AS accepted_fraction,
        avg((confidence/100.0-rating)*(confidence/100.0-rating)) AS brier_score
        FROM ai_runs GROUP BY provider,model,task ORDER BY replies DESC""")]
