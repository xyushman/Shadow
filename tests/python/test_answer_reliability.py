"""Tests for interview-start latency and answer-failure signalling."""

import asyncio
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from api import session_manager as sm
from core import config as config_module
from services.llm_service import LLMManager, MultiLLMManager


def make_test_session():
    session = sm.InterviewSession("test-session")
    sent = []

    async def send_json(message_type, payload):
        sent.append((message_type, payload))

    session._send_json = send_json
    session.llm_manager = mock.Mock()
    session.websocket = object()
    return session, sent


class HealthCheckTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_checks_overlap_instead_of_queuing(self):
        manager = MultiLLMManager()
        active = 0
        peak = 0

        async def check():
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0)  # let the other check start if concurrent
            active -= 1
            return True

        manager.providers = {
            "primary": SimpleNamespace(health_check=check, last_error=""),
            "secondary": SimpleNamespace(health_check=check, last_error=""),
        }

        results = await manager.perform_health_checks()

        self.assertEqual(peak, 2, "provider health checks must run concurrently")
        self.assertEqual(results, {"primary": True, "secondary": True})
        self.assertEqual(manager.last_health_results, results)
        self.assertIsNotNone(manager.last_health_check)


class AnswerFailureTests(unittest.IsolatedAsyncioTestCase):
    make_session = staticmethod(make_test_session)

    async def test_provider_failure_is_sent_as_a_failure(self):
        session, sent = self.make_session()

        async def failing_answer(*args, **kwargs):
            return "All AI providers are currently unavailable.", {
                "error": "all_providers_failed"
            }

        session.llm_manager.get_ai_answer = failing_answer
        await session._answer_question("What is REST?", source="text")

        complete = [p for t, p in sent if t == "ai_answer_complete"]
        self.assertEqual(len(complete), 1)
        self.assertFalse(complete[0]["success"])
        self.assertEqual(complete[0]["answer"], "")
        self.assertIn("unavailable", complete[0]["message"])
        self.assertEqual(complete[0]["source"], "text")

    async def test_answers_are_serialized(self):
        session, _ = self.make_session()
        started = asyncio.Event()
        release = asyncio.Event()
        order = []
        active = 0
        peak = 0

        async def answer(question, *args, **kwargs):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            order.append(question)
            if question == "first":
                started.set()
                await release.wait()
            active -= 1
            return f"answer to {question}", {"success": True}

        session.llm_manager.get_ai_answer = answer
        first = asyncio.create_task(session._answer_question("first", source="text"))
        await started.wait()
        second = asyncio.create_task(session._answer_question("second", source="text"))
        await asyncio.sleep(0)
        self.assertEqual(order, ["first"], "second answer started before the first finished")

        release.set()
        await asyncio.gather(first, second)
        self.assertEqual(peak, 1)
        self.assertEqual(order, ["first", "second"])

    async def test_exception_clears_the_pending_answer(self):
        session, sent = self.make_session()

        async def exploding_answer(*args, **kwargs):
            raise RuntimeError("network down")

        session.llm_manager.get_ai_answer = exploding_answer
        await session._answer_question("What is REST?", source="voice")

        complete = [p for t, p in sent if t == "ai_answer_complete"]
        self.assertEqual(len(complete), 1)
        self.assertFalse(complete[0]["success"])
        self.assertEqual(complete[0]["error"], "processing_error")
        self.assertFalse(any(t == "error" for t, _ in sent))

    async def test_start_interview_reuses_health_results(self):
        session, sent = self.make_session()
        health = {"primary": True, "secondary": False}

        async def initialize(*args, **kwargs):
            return health

        async def noop(*args, **kwargs):
            return None

        session.initialize_managers = initialize
        session._start_native_audio = noop
        session.llm_manager.get_current_preset_info.return_value = {"model": "test-model"}
        session.llm_manager.presets = {}
        session.llm_manager.perform_health_checks.side_effect = AssertionError(
            "health checks must not run a second time"
        )

        await session.handle_start_interview({
            "onboardingData": {},
            "aiProvider": {"provider": "test"},
        })

        initialized = [p for t, p in sent if t == "preset_initialized"]
        self.assertEqual(len(initialized), 1)
        self.assertEqual(initialized[0]["health_status"], health)
        self.assertFalse(any(t == "error" for t, _ in sent))


class LatencyConfigTests(unittest.IsolatedAsyncioTestCase):
    make_session = staticmethod(make_test_session)

    async def test_answer_request_uses_configured_token_cap(self):
        captured = {}

        async def fake_create(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
            )

        manager = LLMManager("Test", "https://example.invalid/v1", "test-key", "test-model")
        manager.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )
        manager.context_manager = SimpleNamespace(
            ensure_context_available=lambda: True,
            get_complete_context=lambda: {
                "persistent": {}, "conversation_history": [], "feedback_notes": []
            },
            add_conversation_exchange=lambda *a, **k: None,
            add_ai_response=lambda *a, **k: None,
        )

        with mock.patch.object(config_module.settings, "LLM_MAX_TOKENS", 1234):
            answer, _ = await manager.get_ai_answer("question")

        self.assertEqual(answer, "ok")
        self.assertEqual(captured["max_tokens"], 1234)

    async def test_final_segment_settles_before_answering(self):
        session, sent = self.make_session()
        delays = []

        async def fake_sleep(seconds):
            delays.append(seconds)

        with mock.patch.object(config_module.settings, "TRANSCRIPT_SETTLE_MS", 250), \
                mock.patch.object(sm.asyncio, "sleep", fake_sleep):
            await session.on_transcript({
                "transcript": "What is REST?", "speaker": 0, "is_final": True,
                "speech_final": True,
            })
            self.assertEqual(delays, [])
            await session.silence_timer

        self.assertEqual(delays, [0.35])
        self.assertTrue(any(t == "interviewer_utterance_end" for t, _ in sent))

    async def test_bare_statement_waits_for_more_speech(self):
        session, _ = self.make_session()

        await session.on_transcript({
            "transcript": "The candidate should be ready.",
            "speaker": 0, "is_final": True, "speech_final": True,
        })

        self.assertIsNone(session.silence_timer)

    async def test_one_word_reaction_is_not_answered(self):
        session, _ = self.make_session()

        await session.on_transcript({
            "transcript": "What?", "speaker": 0, "is_final": True,
            "speech_final": True,
        })

        self.assertIsNone(session.silence_timer)

    async def test_filler_prefixed_instruction_is_answered(self):
        session, _ = self.make_session()
        delays = []

        async def fake_sleep(seconds):
            delays.append(seconds)

        with mock.patch.object(sm.asyncio, "sleep", fake_sleep):
            await session.on_transcript({
                "transcript": "So, tell me about yourself.",
                "speaker": 0, "is_final": True, "speech_final": True,
            })
            await session.silence_timer

        self.assertEqual(delays, [0.8])

    async def test_utterance_end_shortens_the_pending_wait(self):
        session, _ = self.make_session()
        delays = []

        async def fake_sleep(seconds):
            delays.append(seconds)

        with mock.patch.object(sm.asyncio, "sleep", fake_sleep):
            await session.on_transcript({
                "transcript": "What is REST?", "speaker": 0, "is_final": True,
                "speech_final": True,
            })
            self.assertEqual(delays, [])
            pending = session.silence_timer
            await session.on_utterance_end()
            self.assertIsNot(pending, session.silence_timer)
            await session.silence_timer

        self.assertEqual(delays, [0.15])

    async def test_non_question_speech_is_not_answered(self):
        session, sent = self.make_session()
        session.state["auto_mode_enabled"] = True
        answered = []

        async def fake_answer(*args, **kwargs):
            answered.append(args)
            return "answer", {}

        session._answer_question = fake_answer

        async def fake_sleep(_seconds):
            return None

        with mock.patch.object(sm.asyncio, "sleep", fake_sleep):
            await session.on_transcript({
                "transcript": "But with time, they could find that bliss together.",
                "speaker": 0, "is_final": True, "speech_final": True,
            })
            await session._process_aggregated_transcript()

        self.assertEqual(session.transcript_buffer, "")
        self.assertEqual(answered, [])
        self.assertTrue(any(t == "interviewer_utterance_end" for t, _ in sent))

    async def test_question_forms_are_recognized(self):
        prompts = [
            "What is a race condition?",
            "Tell me about a time you disagreed with a teammate.",
            "Explain how a hash table handles collisions.",
            "Given an array of integers, return the two sum.",
            "Why should we hire you",
            "So, tell me about yourself.",
            "Now walk me through your resume.",
            "What's the difference between a process and a thread?",
        ]
        noise = [
            "Emilia.",
            "Having beheld an unthinkable present,",
            "But with time, they could find that bliss together.",
            "They won't.",
            "There is a difference between the two.",
            "An example of this pattern is a mutex.",
            "What?",
            "Why?",
        ]
        for text in prompts:
            self.assertTrue(sm.InterviewSession._looks_like_prompt(text), text)
        for text in noise:
            self.assertFalse(sm.InterviewSession._looks_like_prompt(text), text)


if __name__ == "__main__":
    unittest.main()
