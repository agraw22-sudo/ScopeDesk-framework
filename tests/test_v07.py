from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from scopedesk import advisor, context, integrations, retrieval, search, usage
from scopedesk.__main__ import Console
from scopedesk.core import Workspace


class ResearchTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.app = Console(self.path)
        self.w = self.app.w
        self.addCleanup(self.w.db.close)
        self.addCleanup(self.app.pool.shutdown)
        self.doc = context.save(self.w,"workflow","Payments","Refunds require manager approval.")
        self.config = dict(provider="Local", model="example", port=8080)
        self.w.setting("ai", self.config)

    def test_private_memory_reopens_and_stays_local(self):
        with patch("builtins.input",return_value="private refunds marker"):
            self.app.command("remember Monday meeting")
        reopened = Workspace(self.path)
        self.addCleanup(reopened.db.close)
        self.assertEqual(search.memory(reopened,"marker")[0]["kind"], "memory")
        self.assertNotIn("marker",json.dumps(list(retrieval.passages(reopened))))

    def test_only_current_policy(self):
        path = self.path / "policy.md"
        integrations.subscribe(self.w,"local",path,"Rules","Old policy text")
        integrations.subscribe(self.w,"local",path,"Rules","New policy text")
        self.assertEqual([p["text"] for p in retrieval.lookup(self.w,"policy")],["New policy text"])

    def test_vector_search_persists_and_fails_closed(self):
        context.save(self.w,"reference","Manual","Transport by rail")
        with patch("scopedesk.retrieval.embed",return_value=[[1,0],[0,1]]):
            retrieval.index(self.w,"model",list(retrieval.passages(self.w)))
        reopened = Workspace(self.path)
        self.addCleanup(reopened.db.close)
        with patch("scopedesk.retrieval.embed",return_value=[[1,0]]):
            self.assertEqual(retrieval.lookup(reopened,"reimbursements",True)[0]["source"],"D1@0")
            context.save(self.w,"workflow","Later","Additional material")
            with self.assertRaisesRegex(ValueError,"changed"):
                retrieval.lookup(reopened,"reimbursements",True)

    def test_ollama_contract(self):
        with patch("http.client.HTTPConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"embeddings":[[3,4]]}'
            self.assertEqual(retrieval.embed("encoder",["hello"],10),[[0.6,0.8]])
            conn.assert_called_once_with("127.0.0.1",11434,timeout=10)
            self.assertEqual(conn.return_value.request.call_args.args[1],"/api/embed")
            response.read.return_value = b'{"embeddings":[[NaN,0]]}'
            with self.assertRaises(ValueError):
                retrieval.embed("encoder",["hello"],10)

    def test_incomplete_index_does_not_overwrite(self):
        records = list(retrieval.passages(self.w))
        with patch("scopedesk.retrieval.embed",return_value=[[1,0]]):
            retrieval.index(self.w,"original",records)
        with patch("scopedesk.retrieval.embed",side_effect=TimeoutError), self.assertRaises(TimeoutError):
            retrieval.index(self.w,"other",records)
        self.assertEqual(self.w.db.execute("SELECT model FROM passage_vectors").fetchone()[0],"original")

    def test_quote_and_source_must_match(self):
        good = dict(source="D1@0",claim="Approval needed",quote="manager approval")
        answer = json.dumps(dict(claims=[good,dict(good,source="D2@0"),dict(good,quote="fabricated"),42]))
        checked = retrieval.audit(answer,retrieval.lookup(self.w,"refunds"))
        self.assertEqual(checked["claims for human review"],[good])
        self.assertEqual(checked["unsupported or malformed entries withheld"],3)

    def test_cancelled_rag(self):
        with patch("builtins.input",return_value="no"), patch("builtins.print"), patch("scopedesk.advisor.analyze") as model:
            with self.assertRaisesRegex(ValueError,"Cancelled"):
                self.app.command("rag refunds")
            model.assert_not_called()

    def test_malformed_rag_is_withheld(self):
        with patch("builtins.input",return_value="YES"),patch("builtins.print") as output, \
                patch("scopedesk.advisor.analyze",return_value="unsupported model output"):
            self.app.command("rag refunds")
        self.assertNotIn("unsupported model output",str(output.call_args_list))
        self.assertEqual(self.w.db.execute("SELECT citations FROM ai_runs").fetchone()[0],"Inconclusive")

    def test_rates_feedback_and_unknown_usage(self):
        usage.prices(self.w,self.config,1,2)
        reply = usage.Reply("hidden answer",dict(input_tokens=100,output_tokens=50))
        key = usage.record(self.w,self.config,reply,"chat",0.3,1)
        usage.record(self.w,self.config,"no usage","chat",0.1,0)
        usage.rate(self.w,key,80,"yes")
        stats = usage.comparison(self.w)[0]
        self.assertEqual(stats["priced_replies"],1)
        self.assertAlmostEqual(stats["estimated_usd"],0.0002)
        self.assertAlmostEqual(stats["brier_score"],0.04)
        self.assertEqual(stats["mean_route_ms"],200)
        with self.assertRaises(ValueError):
            usage.prices(self.w,self.config,float("nan"),1)

    def test_provider_usage_parsing(self):
        with patch("http.client.HTTPConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"choices":[{"message":{"content":"reply"}}],"usage":{"prompt_tokens":11,"completion_tokens":7}}'
            reply = advisor.analyze(**self.config,packet="{}")
            self.assertEqual(reply.tokens,(11,7))
