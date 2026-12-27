"""Exercise the pinned SDKs with simulated HTTP replies. No API keys or network."""

import asyncio
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
if __name__ != "__main__" or Path(sys.prefix).resolve() != (ROOT / ".venv-eval").resolve():
    raise SystemExit("Run check_judges.py as a script with .venv-eval.")
sys.path.insert(0, str(ROOT))
from evaluation.deepeval.scripts.check_environment import offline  # noqa: E402

# Windows creates a loopback socket pair when constructing the event loop.
loop = asyncio.new_event_loop()
sys.addaudithook(offline)
for variable in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY"):
    os.environ.pop(variable, None)

import httpx  # noqa: E402

from evaluation.deepeval.comparison import (  # noqa: E402
    DATA,
    ComparisonJudge,
    config,
    examples,
    run,
)
from evaluation.deepeval.judges import runtime, transport  # noqa: E402
from evaluation.deepeval.judges.config import PROFILES, JudgeConfig, JudgeError  # noqa: E402

# isort: split
# The runtime must set the privacy and retry options before DeepEval loads.
from deepeval.metrics.answer_relevancy.schema import Statements  # noqa: E402
from deepeval.metrics.faithfulness.schema import Verdicts  # noqa: E402
from deepeval.metrics.g_eval.schema import ReasonScore  # noqa: E402
from deepeval.metrics.utils import initialize_model  # noqa: E402

VALID = '{"verdicts":[{"verdict":"yes","reason":"Fictif"}]}'


def synthetic_replies():
    """Replay only Groq's synthetic decisions. No prompts, keys or course outputs."""
    path = DATA.with_name("synthetic_v1_verdicts.json")
    recorded = json.loads(path.read_text(encoding="utf8"))
    for case in examples():
        row = recorded[case["id"]]
        yield '{"truths":["mock"]}'
        for name, key in (("faithfulness", "claims"), ("relevancy", "statements")):
            verdicts = [{"verdict": v, "reason": "mock"} for v in row[name]]
            yield json.dumps({key: [f"mock {i}" for i in range(len(verdicts))]})
            yield json.dumps({"verdicts": verdicts})
        yield json.dumps({"score": row["correctness"], "reason": "mock"})


def reply(provider, text=VALID, *, truncated=False, wrong=False):
    model = "unexpected" if wrong else PROFILES[provider].model
    if provider == "gemini":
        data = {
            "modelVersion": model,
            "candidates": [
                {
                    "finishReason": "MAX_TOKENS" if truncated else "STOP",
                    "content": {"role": "model", "parts": [{"text": text}]},
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 9,
                "candidatesTokenCount": 5,
                "totalTokenCount": 14,
            },
        }
    else:
        data = {
            "id": "mock",
            "created": 0,
            "object": "chat.completion",
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "length" if truncated else "stop",
                    "message": {"role": "assistant", "content": text},
                }
            ],
            "usage": {"prompt_tokens": 9, "completion_tokens": 5, "total_tokens": 14},
        }
    return httpx.Response(200, json=data)


class JudgeChecks(unittest.TestCase):
    def setUp(self):
        settings = {}
        for name, p in PROFILES.items():
            settings["EVAL_JUDGE_PROVIDER" + p.suffix] = name
            settings["EVAL_JUDGE_MODEL" + p.suffix] = p.model
            settings[p.key_env] = "dummy-" + name
        self.env = self.enterContext(patch.object(runtime, "dotenv_values", return_value=settings))
        self.send = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request"))
        self.clock = self.enterContext(patch.object(transport, "time"))
        self.now = 0
        self.clock.monotonic.side_effect = lambda: self.now
        self.clock.sleep.side_effect = lambda t: setattr(self, "now", self.now + t)

    def judge(self, provider, **options):
        return runtime.Judge(JudgeConfig(provider=provider, **options), confirmed_free=True)

    def test_default_judge_and_free_confirmation(self):
        self.assertEqual(JudgeConfig().provider, "groq")
        self.assertEqual(PROFILES[JudgeConfig().provider].model, "openai/gpt-oss-120b")
        self.assertEqual(JudgeConfig(provider="gemini").provider, "gemini")
        with self.assertRaises(JudgeError):
            runtime.Judge(JudgeConfig())
        with self.assertRaises(ValueError):
            JudgeConfig(provider="auto")
        self.env.return_value["EVAL_JUDGE_MODEL"] = "different"
        with self.assertRaises(JudgeError):
            self.judge("gemini")
        self.send.assert_not_called()

    def test_sdk_contracts_sync_and_async(self):
        for provider in PROFILES:
            self.send.side_effect = [
                reply(provider),
                reply(provider, '{"statements":["Fictif"]}'),
                reply(provider, '{"score":4,"reason":"Fictif"}'),
                reply(provider, "ok"),
            ]
            with self.judge(provider, timeout_seconds=17) as judge:
                self.assertIs(initialize_model(judge)[0], judge)
                value = judge.generate_with_schema("private input", schema=Verdicts)
                self.assertEqual(value.verdicts[0].verdict, "yes")
                request = self.send.call_args.args[0]
                body = json.loads(request.content)
                self.assertEqual(request.extensions["timeout"]["read"], 17)
                if provider == "groq":
                    fmt = body["response_format"]["json_schema"]
                    self.assertTrue(fmt["strict"])
                    self.assertNotIn("$ref", json.dumps(fmt["schema"]))
                    obj = fmt["schema"]["properties"]["verdicts"]["items"]
                    self.assertFalse(obj["additionalProperties"])
                    self.assertEqual(set(obj["required"]), {"verdict", "reason"})
                    self.assertEqual(obj["properties"]["reason"]["type"], "string")
                    self.assertEqual(request.headers["authorization"], "Bearer dummy-groq")
                else:
                    self.assertEqual(request.headers["x-goog-api-key"], "dummy-gemini")
                    cfg = body["generationConfig"]
                    self.assertEqual(cfg["responseMimeType"], "application/json")
                    self.assertNotIn("temperature", cfg)
                result = loop.run_until_complete(
                    judge.a_generate_with_schema("x", schema=Statements)
                )
                self.assertEqual(result.statements, ["Fictif"])
                self.assertEqual(judge.generate("x", ReasonScore).score, 4)
                self.assertEqual(judge.generate("x"), "ok")
                report = judge.report()
                self.assertNotIn("dummy", json.dumps(report))
                self.assertNotIn("private", json.dumps(report))
                self.assertEqual([a["tokens"] for a in report["attempts"]], [14] * 4)
                self.assertEqual(self.now, 60)
                self.now = 0

    def test_fail_closed_without_plain_text_fallback(self):
        for provider in PROFILES:
            for response in (
                reply(provider, "private-invalid-json"),
                reply(provider, wrong=True),
                reply(provider, truncated=True),
                httpx.Response(401, text="private-error"),
                httpx.Response(307, headers={"location": "https://example.invalid"}),
            ):
                self.send.reset_mock()
                self.send.return_value = response
                with self.judge(provider) as judge, self.assertRaises(JudgeError) as raised:
                    judge.generate_with_schema("private input", schema=Verdicts)
                self.assertNotIn("private", str(raised.exception))
                self.send.assert_called_once()

    def test_quota_stops_the_run(self):
        for provider in PROFILES:
            self.send.reset_mock()
            self.send.return_value = httpx.Response(429, headers={"retry-after": "60"})
            with self.judge(provider) as judge:
                for _ in range(2):
                    with self.assertRaisesRegex(JudgeError, "quota"):
                        judge.generate("x")
            self.send.assert_called_once()

    def test_retry_after_and_request_cap(self):
        for provider in PROFILES:
            self.send.side_effect = [
                httpx.Response(503, headers={"retry-after": "4"}),
                reply(provider),
            ]
            with self.judge(provider, max_requests=2) as judge:
                judge.generate("x", Verdicts)
                with self.assertRaisesRegex(JudgeError, "request budget"):
                    judge.generate("x", Verdicts)
                self.assertEqual([a["status"] for a in judge.report()["attempts"]], [503, 200])
                self.clock.sleep.assert_called_with(4)

    def test_token_limits_block_before_sending(self):
        for limits in ({"max_tokens": 50}, {"tokens_per_minute": 50}):
            with self.judge("groq", **limits) as judge, self.assertRaisesRegex(JudgeError, "token"):
                judge.generate("x", Verdicts)
        self.send.assert_not_called()

    def test_backoff_is_bounded_and_shared_with_failed_attempts(self):
        self.send.side_effect = [httpx.Response(503) for _ in range(3)]
        with self.judge("groq", requests_per_minute=5, max_retries=2) as judge:
            with self.assertRaisesRegex(JudgeError, "503"):
                judge.generate("x")
            self.assertEqual(self.now, 3)
            self.assertEqual(self.send.call_count, 3)
            self.assertEqual(judge.report()["tokens_reported"], 0)
            self.assertGreater(judge.report()["tokens_budgeted"], 0)

    def test_unapproved_destination_and_model_are_blocked(self):
        with self.judge("groq") as judge:
            for url in (
                "https://example.invalid",
                "https://api.groq.com/openai/v1/chat/completions",
            ):
                with self.assertRaises(JudgeError):
                    judge._http.post(url, json={"model": "another-model"})
        self.send.assert_not_called()

    def test_course_metrics_and_resume(self):
        from evaluation.deepeval.scripts.grade_course import course_config, grade

        inputs = [
            dict(
                id="g001",
                input="A?",
                actual_output="A [S1]",
                expected_output="A",
                retrieval_context=["[S1] " + "A " * 4300],
            )
        ]
        outputs = [
            '{"truths":["A"]}',
            '{"claims":["A"]}',
            VALID,
            '{"statements":["A"]}',
            VALID,
            '{"score":9,"reason":"mock"}',
        ]
        self.send.side_effect = [reply("groq", out) for out in outputs]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for cap, complete in [(3, False), (3, True), (3, True)]:
                with ComparisonJudge(course_config(cap), confirmed_free=True) as judge:
                    self.assertEqual(grade(judge, folder, inputs, "fixture"), complete)
            self.assertEqual(self.send.call_count, 6)
            state = json.loads((folder / "groq.json").read_bytes())
            self.assertEqual(len(state["results"]), 3)
            self.assertTrue(all(r["pass"] and "agrees" not in r for r in state["results"]))
            with ComparisonJudge(course_config(3), confirmed_free=True) as judge:
                with self.assertRaises(JudgeError):
                    grade(judge, folder, inputs, "changed")
            self.assertEqual(self.send.call_count, 6)

    def test_seven_cases_through_real_metrics_and_resume(self):
        for provider in PROFILES:
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
                folder = Path(tmp)
                data = [
                    '{"truths":["mock"]}',
                    '{"claims":["mock"]}',
                    VALID,
                    '{"statements":["mock"]}',
                    VALID,
                    '{"score":9,"reason":"mock"}',
                ]
                outputs = synthetic_replies() if provider == "groq" else data * 7
                self.send.side_effect = [reply(provider, item) for item in outputs]
                with ComparisonJudge(config(provider, 6), confirmed_free=True) as j:
                    self.assertFalse(run(j, folder))
                    self.assertEqual(j.report()["requests"], 6)
                with ComparisonJudge(config(provider, 42), confirmed_free=True) as j:
                    self.assertTrue(run(j, folder))
                    self.assertTrue(run(j, folder))
                    self.assertEqual(j.report()["requests"], 36)
                result = json.loads(next(folder.glob("*.json")).read_text("utf-8"))
                self.assertEqual(len(result["results"]), 21)
                if provider == "groq":
                    grades = result["results"]
                    self.assertTrue(all(g["agrees"] for g in grades))
                    scores = {(g["id"], g["metric"]): g["score"] for g in grades}
                    self.assertEqual(len(scores), 21)
                    self.assertEqual(scores["S7", "faithfulness"], 0.5)
                    self.assertEqual(scores["S3", "faithfulness"], 0)
                else:
                    self.assertEqual(result["results"][2]["score"], 0.9)
                self.assertEqual(sum(len(r["attempts"]) for r in result["results"]), 42)
                self.assertFalse(result.get("in_flight"))

    def test_reuse_extractions_after_rejected_verdict(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            self.send.side_effect = [
                reply("groq", '{"truths":["mock"]}'),
                reply("groq", '{"claims":["mock"]}'),
                httpx.Response(400, text="schema error"),
                reply("groq"),
            ]
            with ComparisonJudge(config("groq", 3), confirmed_free=True) as judge:
                self.assertFalse(run(judge, folder))
                self.assertEqual(judge.report()["requests"], 3)
            with ComparisonJudge(config("groq", 1), confirmed_free=True) as judge:
                self.assertFalse(run(judge, folder))
                self.assertEqual(judge.report()["requests"], 1)
            data = json.loads((folder / "groq.json").read_text(encoding="utf-8"))
            self.assertEqual(data["results"][-1]["score"], 1)
            body = json.loads(self.send.call_args.args[0].content)
            prompt = body["messages"][0]["content"]
            self.assertIn("EVERY verdict", prompt)
            self.assertNotIn("No 'reason' needed", prompt)
            self.assertNotIn("Provide a 'reason' ONLY", prompt)


try:
    unittest.main(verbosity=2)
finally:
    loop.close()
