import json
import os
import unittest
from unittest.mock import patch

from scopedesk.advisor import PROVIDERS, analyze


class ProviderContracts(unittest.TestCase):
    def test_cloud_request_shapes(self):
        for name in ("OpenAI","Gemini","Anthropic","OpenRouter"):
            with self.subTest(name=name),patch.dict(os.environ,{PROVIDERS[name][1]:"fixture-key"}),patch("http.client.HTTPSConnection") as connection:
                reply = connection.return_value.getresponse.return_value
                reply.status = 200
                reply.read.return_value = json.dumps({"content":[{"type":"text","text":"review"}],
                    "choices":[{"message":{"content":"review"}}]}).encode()
                self.assertEqual(analyze(name,"test-model","untrusted capture"),"review")
                method,path,body,headers = connection.return_value.request.call_args.args
                self.assertEqual(method,"POST")
                self.assertTrue(PROVIDERS[name][0].endswith(path))
                payload = json.loads(body)
                self.assertEqual(payload["messages"][-1],{"role":"user","content":"untrusted capture"})
                self.assertNotIn("tools",payload)
                if name=="Anthropic":
                    self.assertIn("system",payload)
                    self.assertEqual("fixture-key",headers["x-api-key"])
                else:
                    self.assertEqual("system",payload["messages"][0]["role"])
                    self.assertEqual("Bearer fixture-key",headers["Authorization"])

    def test_redirect_block(self):
        with patch("http.client.HTTPConnection") as connection:
            connection.return_value.getresponse.return_value.status = 307
            with self.assertRaisesRegex(ValueError,"307"):
                analyze("Local","model","packet")
            self.assertEqual(connection.return_value.request.call_count,1)

    def test_retry_budget(self):
        with patch("http.client.HTTPConnection") as connection,patch("time.sleep"):
            connection.return_value.getresponse.return_value.status = 503
            with self.assertRaisesRegex(ValueError,"503"):
                analyze("Local","model","packet",retries=2)
            self.assertEqual(connection.return_value.request.call_count,3)

