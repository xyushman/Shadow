import uuid
import asyncio
import base64
import re
import time
from typing import Any, Dict, Optional
from fastapi import WebSocket

from .utils import send_json
from core.config import settings
from services.llm_service import MultiLLMManager
from services.stt_service import DeepgramManager
from services.vision_service import vision_service

# Session TTL: 30 minutes of inactivity with no WebSocket connected
SESSION_TTL_SECONDS = 30 * 60

class InterviewSession:
    """
    Represents a single, stateful interview session.
    This object persists even if the WebSocket connection is lost.
    """
    def __init__(self, session_id: str):
        self.session_id: str = session_id
        self.websocket: Optional[WebSocket] = None
        self.llm_manager: Optional[MultiLLMManager] = None
        self.stt_manager: Optional[DeepgramManager] = None
        self.is_active: bool = False
        self.state: Dict[str, Any] = {
            "is_muted": False,
            "process_all_speakers": True,
            "is_universally_muted": False,
            "response_mode": "concise",
            "answer_mode": "automatic",
            "auto_mode_enabled": True,
        }
        self.transcript_buffer: str = ""
        self.last_question: str = ""
        self._last_final_role: Optional[str] = None
        self._last_answered: tuple = ("", 0.0)
        self._utterance_seq: int = 0
        self.silence_timer: Optional[asyncio.Task] = None
        self.last_activity_time: float = time.time()
        # Native (prompt-free) audio capture. Active only when the backend can
        # read the mic + WASAPI loopback itself, so the browser never has to
        # request getDisplayMedia/getUserMedia.
        self.audio_capture = None
        self.native_audio_active: bool = False
        # Deepgram diarization numbers speakers arbitrarily. Map the first
        # voice to the interviewer and the second to the candidate so both the
        # UI and the answer logic agree on who said what.
        self._speaker_roles: Dict[int, str] = {}
        # One answer at a time. Two overlapping streams would interleave chunks
        # in the UI and make both answers look broken.
        self._answer_lock = asyncio.Lock()

    def _touch(self):
        """Update last activity time."""
        self.last_activity_time = time.time()

    async def _send_json(self, type: str, payload: dict):
        """Safely sends a JSON message to the client's websocket."""
        if self.websocket:
            self._touch()
            await send_json(self.websocket, type, payload)

    async def handle_verify_deepgram(self, payload: dict):
        """Handles the deepgram verification request from the client."""
        from services.stt_service import verify_deepgram_api_key
        self._touch()
        print(f"➡️ [BACKEND] Received 'verify_deepgram' for session {self.session_id}")
        try:
            is_valid = await verify_deepgram_api_key()
        except Exception as exc:
            print(f"❌ Deepgram verification crashed: {type(exc).__name__}: {exc}")
            is_valid = False
        print(f"⬅️ [BACKEND] Sending 'api_key_status' for Deepgram. Valid: {is_valid}")
        await self._send_json("api_key_status", {"service": "deepgram", "valid": is_valid})

    async def handle_start_interview(self, payload: dict):
        """Handles the 'start_interview' message."""
        self._touch()
        print(f"🎬 Session {self.session_id}: Starting interview...")
        try:
            self._speaker_roles = {}
            self.transcript_buffer = ""
            self._last_final_role = None
            primary_provider_config = payload.get('aiProvider')
            secondary_provider_config = payload.get('aiSecondaryProvider')
            primary_vision_config = payload.get('visionProvider')
            secondary_vision_config = payload.get('visionSecondaryProvider')
            onboarding_context = payload.get('onboardingData', {})
            
            self.state["is_muted"] = payload.get('is_muted', False)
            self.state["process_all_speakers"] = payload.get('process_all_speakers', True)
            self.state["is_universally_muted"] = payload.get('is_universally_muted', False)
            self.state["response_mode"] = payload.get('response_mode', 'concise')
            self.state["answer_mode"] = payload.get('answer_mode', 'automatic')
            self.state["auto_mode_enabled"] = payload.get('auto_mode_enabled', True)
            native_index = payload.get('nativeMicIndex')
            self.state["native_mic_index"] = int(native_index) if native_index is not None else None
            self.state["native_channels"] = 1

            # Probe before the STT socket is created: native capture can keep
            # the mic and system loopback on separate Deepgram channels, while
            # the browser fallback only has one mixed stream and must diarize.
            native_ok = False
            try:
                from services.audio_capture import probe_native_audio
                native_ok = bool((await asyncio.to_thread(probe_native_audio)).get("available"))
            except Exception as probe_err:
                print(f"⚠️ Native audio probe failed: {probe_err}")
            stt_channels = 2 if native_ok else 1

            health_results = await self.initialize_managers(
                primary_provider_config, secondary_provider_config,
                primary_vision_config, secondary_vision_config,
                onboarding_context, stt_channels=stt_channels,
            )
            await self._start_native_audio(channels=stt_channels)

            # If the interview starts in vision mode / universal pause, no audio
            # will flow. Closing the socket here prevents the idle Deepgram
            # timeout from filling the log until the user unpauses.
            if self.state.get("is_universally_muted") and self.stt_manager:
                await self.stt_manager.finish()
            
            current_preset = self.llm_manager.get_current_preset_info()
            await self._send_json("preset_initialized", {
                "current_preset": current_preset,
                "available_presets": list(self.llm_manager.presets.keys()),
                "health_status": health_results
            })
            print(f"Session {self.session_id}: Interview started and managers initialized.")

            # Hide-by-default stealth: hide the Nyx window so it is absent
            # from screen shares. Retry until actually hidden.
            import window_manager as _wm
            wm = getattr(_wm, "window_manager", None)
            # Only hide-by-default mode hides the window on interview start;
            # Cluely-style (WDA_EXCLUDEFROMCAPTURE) keeps it visible to the user.
            if wm is not None and getattr(wm, "hwnd", None) and getattr(wm, "stealth_active", False):
                for _attempt in range(3):
                    try:
                        wm.hide_window()
                    except Exception as _e:
                        print(f"hide_window attempt {_attempt+1} failed: {_e}")
                    try:
                        import ctypes
                        if not ctypes.windll.user32.IsWindowVisible(wm.hwnd):
                            break
                    except Exception:
                        break
                print("Nyx hidden for stealth (interview started).")
        except Exception as e:
            print(f"❌ CRITICAL: Session {self.session_id}: Failed to start interview: {e}")
            await self._send_json("error", {"message": f"Failed to initialize AI providers: {str(e)}"})

    async def handle_audio_chunk(self, payload: dict):
        """Handles incoming audio chunks. Only used when native capture is off."""
        self._touch()
        if self.native_audio_active:
            # Backend is already feeding Deepgram directly; drop the browser copy.
            return
        if self.stt_manager and not self.state.get("is_universally_muted", False):
            encoded = payload.get('audio_b64')
            if encoded:
                try:
                    audio_data = base64.b64decode(encoded)
                except (ValueError, TypeError) as decode_err:
                    print(f"⚠️ Discarding malformed audio chunk: {decode_err}")
                    return
            else:
                # Legacy shape: audio as a JSON array of byte values.
                audio_data = bytes(payload.get('audio', []))
            self.state["is_muted"] = payload.get('is_muted', False)
            if audio_data:
                await self.stt_manager.send_audio(audio_data)

    async def handle_config_update(self, payload: dict):
        """Handles configuration updates from the client."""
        self._touch()
        was_universally_muted = self.state.get("is_universally_muted", False)
        if 'processAllSpeakers' in payload:
            self.state["process_all_speakers"] = payload['processAllSpeakers']
        if 'isUniversallyMuted' in payload:
            self.state["is_universally_muted"] = bool(payload['isUniversallyMuted'])
        if 'isMicMuted' in payload:
            self.state["is_muted"] = payload['isMicMuted']
        if 'responseMode' in payload:
            self.state["response_mode"] = payload['responseMode']
        if 'autoModeEnabled' in payload:
            self.state["auto_mode_enabled"] = payload['autoModeEnabled']
        if 'answerMode' in payload:
            self.state["answer_mode"] = payload['answerMode']
        await self._send_json("config_updated", self.state)

        # Universal mute (vision mode / interview pause) stops audio at the
        # source, so the Deepgram socket would time out idle after ~10 s and
        # spray reconnect errors. Close it on pause and reopen on resume.
        if self.state["is_universally_muted"] != was_universally_muted:
            await self._set_capture_paused(self.state["is_universally_muted"])

    async def handle_switch_preset(self, payload: dict):
        """Handles preset switching."""
        self._touch()
        if not self.llm_manager:
            return await self._send_json("error", {"message": "AI providers not initialized"})
        
        preset_key = payload.get('preset_key')
        success, result = await self.llm_manager.switch_preset(preset_key)
        
        if success:
            await self._send_json("preset_switched", {"success": True, **result})
        else:
            await self._send_json("preset_switch_failed", {"success": False, **result})

    async def handle_vision_analysis(self, payload: dict):
        """Handles vision analysis requests."""
        self._touch()
        try:
            print(f"🔍 Session {self.session_id}: Processing vision analysis request...")
            
            screenshots = payload.get('screenshots', [])
            vision_config = payload.get('visionConfig', {})
            languages = payload.get('languages', [])
            
            if not screenshots:
                await self._send_json("vision_analysis_result", {
                    "success": False,
                    "error": "No screenshots provided for analysis"
                })
                return

            from services.vision_service import dedupe_screenshots
            total_before = len(screenshots)
            screenshots = dedupe_screenshots(screenshots)
            if len(screenshots) < total_before:
                print(f"♻️ Dropped {total_before - len(screenshots)} duplicate screenshot(s) before analysis")
            
            if not vision_config or not vision_config.get('provider') or not vision_config.get('model'):
                # The client occasionally sends this before presets settle.
                # Fall back to the first configured vision manager instead of
                # refusing to read the screenshot.
                primary = vision_service.active_vision_providers.get('primary') or next(
                    iter(vision_service.active_vision_providers.values()), None
                )
                if primary is None:
                    await self._send_json("vision_analysis_result", {
                        "success": False,
                        "error": "Vision provider configuration missing"
                    })
                    return
                vision_config = {"provider": primary.provider_name, "model": primary.model_name}
            
            provider_name = vision_config['provider']
            model_name = vision_config['model']
            
            print(f"🧠 Analyzing {len(screenshots)} screenshots with {provider_name}-{model_name}")
            
            analysis, result_info = await vision_service.analyze_coding_problem(
                provider_name=provider_name,
                model_name=model_name,
                screenshots=screenshots,
                languages=languages
            )
            
            await self._send_json("vision_analysis_result", {
                "success": result_info.get("success", False),
                "analysis": analysis,
                "provider": provider_name,
                "model": model_name,
                "screenshot_count": len(screenshots),
                "languages": languages,
                **result_info
            })
            
            if result_info.get("success"):
                print(f"✅ Session {self.session_id}: Vision analysis completed successfully")
            else:
                print(f"⚠️ Session {self.session_id}: Vision analysis failed — "
                      f"{result_info.get('error')} ({result_info.get('detail', '')})")
            
        except Exception as e:
            print(f"❌ CRITICAL: Session {self.session_id}: Vision analysis failed: {e}")
            await self._send_json("vision_analysis_result", {
                "success": False,
                "error": f"Vision analysis failed: {str(e)}"
            })

    async def handle_answer_feedback(self, payload: dict):
        """Candidate rated the last AI answer (Alt+G good / Alt+B missed)."""
        self._touch()
        rating = "good" if payload.get("rating") == "good" else "bad"
        answer = str(payload.get("answer") or "")[:400]
        print(f"🎯 Session {self.session_id}: Answer feedback = {rating}")
        context = getattr(self.llm_manager, "shared_context", None) if self.llm_manager else None
        if context:
            context.add_answer_feedback(rating, answer)
        await self._send_json("answer_feedback_ack", {"rating": rating})

    async def handle_end_interview(self, payload: dict):
        """Handles the end of an interview."""
        print(f"🛑 Session {self.session_id}: Ending interview.")
        await self.cleanup()
        session_manager.remove_session(self.session_id)
        # Bring the UI back once the interview (and any screen share) is over.
        import window_manager as _wm
        wm = getattr(_wm, "window_manager", None)
        if wm is not None and getattr(wm, "hwnd", None) and getattr(wm, "stealth_active", False):
            try:
                wm.show_window()
            except Exception as _e:
                print(f"⚠️ show_window failed: {_e}")

    async def handle_reset_session(self, payload: dict):
        """Handles the reset of a session's context."""
        self._touch()
        print(f"🔄 Session {self.session_id}: Resetting interview context...")
        self.transcript_buffer = ""
        self._speaker_roles = {}
        self._last_final_role = None
        if self.silence_timer:
            self.silence_timer.cancel()
        
        if self.llm_manager:
            self.llm_manager.reset_context()

        await self._send_json("session_reset_complete", {"status": "ok"})
        print(f"✅ Session {self.session_id}: Context has been reset.")

    async def initialize_managers(self, primary_provider_config, secondary_provider_config, primary_vision_config, secondary_vision_config, onboarding_context, stt_channels=1):
        """Initializes all necessary managers for the session."""
        self.llm_manager = MultiLLMManager()
        config_loaded = self.llm_manager.load_configuration(
            primary_config=primary_provider_config,
            secondary_config=secondary_provider_config
        )
        if not config_loaded:
            raise ValueError("Failed to load AI provider configuration.")
        
        self.llm_manager.initialize_candidate_context(onboarding_context)
        vision_service.set_context_manager(self.llm_manager.shared_context)
        health_results = await self.llm_manager.perform_health_checks()

        vision_loaded = vision_service.load_vision_providers(
            primary_config=primary_vision_config,
            secondary_config=secondary_vision_config
        )
        if not vision_loaded:
            print(f"⚠️ Session {self.session_id}: No vision providers loaded — screenshots will fail until configured")

        user_languages = onboarding_context.get('selectedLanguages', [])
        self.stt_manager = DeepgramManager(
            self.on_transcript, user_languages, channels=stt_channels,
            utterance_end_callback=self.on_utterance_end,
            speech_started_callback=self.on_speech_started,
        )
        started = await self.stt_manager.start()
        if not started:
            # The manager keeps retrying, but the UI should say why no words
            # are arriving instead of looking healthy and silent.
            await self._send_json("stt_status", {
                "connected": False,
                "message": "Speech-to-text could not connect. Retrying in the background.",
            })
        
        self.is_active = True
        return health_results

    async def _answer_question(self, question: str, source: str = "voice"):
        """Streams an answer for a question to the client (shared by voice/text/regenerate)."""
        question = (question or "").strip()
        if not question:
            return
        if not self.llm_manager or not self.websocket:
            return

        self.last_question = question
        acquired = False

        try:
            if source == "voice":
                # A spoken question is only useful while it is current. If a
                # previous answer is still streaming, waiting behind it put a
                # stale answer on screen seconds late; drop it instead.
                try:
                    await asyncio.wait_for(
                        self._answer_lock.acquire(),
                        timeout=max(1.0, settings.STALE_QUESTION_WAIT_S),
                    )
                    acquired = True
                except asyncio.TimeoutError:
                    print(f"⏭️ Session {self.session_id}: dropping a stale question — "
                          f"the previous answer is still running")
                    await self._send_json("ai_answer_complete", {
                        "answer": "",
                        "question": question,
                        "source": source,
                        "success": False,
                        "error": "superseded",
                        "message": "Skipped: a newer answer was already in flight.",
                    })
                    return
            else:
                await self._answer_lock.acquire()
                acquired = True

            try:
                await self._send_json("ai_processing_started", {"question": question, "source": source})

                async def stream_callback(chunk: str, chunk_type: str):
                    return await self._send_json("ai_answer_chunk", {"chunk": chunk, "chunk_type": chunk_type})

                # A spoken question is answered inside the interview, so the
                # whole fallback chain gets a shorter budget than a manual one.
                budget = (settings.LIVE_ANSWER_BUDGET_S if source in ("voice", "manual")
                          else settings.LLM_TOTAL_TIMEOUT_S)
                answer, result_info = await self.llm_manager.get_ai_answer(
                    question, stream_callback,
                    response_style=self.state.get("response_mode"),
                    deadline=time.monotonic() + budget,
                )

                # Failures carry an `error` key (and may omit `success`). Mark them
                # explicitly so the UI clears the "Thinking..." bubble instead of
                # rendering the error string as if it were an answer. A plain
                # result_info with neither key is a success, as returned by older
                # callers and by the answer-mode tests.
                if result_info.get("success") is False or "error" in result_info:
                    result_info["success"] = False
                    result_info["message"] = answer
                    answer = ""

                await self._send_json("ai_answer_complete", {
                    "answer": answer,
                    "question": question,
                    "source": source,
                    **result_info,
                })
                self._last_answered = (question, time.time())
                print(f"🤖 AI STREAMING COMPLETE for session {self.session_id} (source={source})")

            except Exception as e:
                print(f"❌ CRITICAL: Error answering question for session {self.session_id}: {e}")
                await self._send_json("ai_answer_complete", {
                    "answer": "",
                    "question": question,
                    "source": source,
                    "success": False,
                    "error": "processing_error",
                    "message": "Error processing transcript.",
                })
        finally:
            if acquired:
                self._answer_lock.release()

    async def _process_aggregated_transcript(self):
        """Processes the buffered transcript after a period of silence."""
        if not self.transcript_buffer:
            return

        transcript = self.transcript_buffer
        self.transcript_buffer = ""
        self.last_question = transcript

        # Close the transcript card for this utterance either way.
        await self._send_json("interviewer_utterance_end", {"question": transcript})

        if not self._looks_like_prompt(transcript):
            print(f"⏭️ Silence after non-question speech — not answering: {transcript[:80]}")
            self.last_question = ""
            return

        print(f"✅ Silence detected. Processing transcript for session {self.session_id}: {transcript}")
        if not self.llm_manager or not self.websocket:
            return

        if not self.state.get("auto_mode_enabled", True):
            print("⏸️ Auto mode disabled - storing transcript without answering")
            self.last_question = transcript
            return
        await self._answer_question(transcript, source="voice")

    async def handle_force_answer(self, payload: dict):
        """Answers the last utterance now, without waiting for auto mode.

        Manual mode still transcribes and buffers interviewer speech; this is
        the trigger the UI/hotkey uses to send that buffered question.
        """
        self._touch()
        question = (payload or {}).get('question') or self.transcript_buffer or self.last_question
        question = (question or "").strip()
        if not question:
            await self._send_json("error", {"message": "No question has been heard yet."})
            return
        if not self.llm_manager:
            await self._send_json("error", {"message": "AI providers not initialized"})
            return
        # The trigger can race the automatic answer for the same utterance.
        # Do not queue a second identical answer in that window.
        if (question == self._last_answered[0]
                and time.time() - self._last_answered[1] < 6.0):
            print("⏭️ force_answer: this question was just answered")
            return
        self.transcript_buffer = ""
        await self._answer_question(question, source="manual")

    async def handle_ask_text(self, payload: dict):
        """Answers a plain-text question (clipboard paste / typed) with no OCR needed."""
        self._touch()
        text = (payload or {}).get('text', '')
        if not text or not text.strip():
            await self._send_json("error", {"message": "No text provided to answer."})
            return
        if not self.llm_manager:
            await self._send_json("error", {"message": "AI providers not initialized"})
            return
        await self._answer_question(text, source="text")

    async def handle_regenerate(self, payload: dict):
        """Re-answers a previous question, optionally on a different model preset."""
        self._touch()
        payload = payload or {}
        question = payload.get('question', '') or getattr(self, 'last_question', '')
        if not question or not question.strip():
            await self._send_json("error", {"message": "No question provided to regenerate."})
            return
        preset_key = payload.get('preset_key')
        if preset_key:
            if not self.llm_manager:
                await self._send_json("error", {"message": "AI providers not initialized"})
                return
            success, result = await self.llm_manager.switch_preset(preset_key)
            if success:
                await self._send_json("preset_switched", {"success": True, **result})
        await self._answer_question(question, source="regenerate")

    def _role_for_speaker(self, speaker: int) -> str:
        """Assign stable roles to diarized voices (first heard = interviewer)."""
        try:
            speaker = int(speaker)
        except (TypeError, ValueError):
            speaker = 0
        if speaker not in self._speaker_roles:
            self._speaker_roles[speaker] = (
                "interviewer" if not self._speaker_roles else "candidate"
            )
        return self._speaker_roles[speaker]

    async def on_transcript(self, data):
        """Callback from Deepgram: label the speaker and buffer questions."""
        if self.state.get("is_universally_muted"):
            return

        self._touch()
        transcript = data.get('transcript', '').strip()
        is_final = data.get('is_final', False)
        speech_final = data.get('speech_final', False)
        channel = data.get('channel', 0)
        if self.state.get("native_channels") == 2:
            # Split stereo: the mic is always the candidate, the system
            # loopback is always the interviewer. No diarization guesswork.
            role = "interviewer" if int(channel) == 1 else "candidate"
            data['role'] = role
        else:
            role = self._role_for_speaker(data.get('speaker', 0))
            data['role'] = role
        # One id per interviewer utterance. Every sentence of a monologue shares
        # it, so the UI keeps one transcript card instead of one per sentence.
        if role == "interviewer":
            if is_final and not self.transcript_buffer and transcript:
                self._utterance_seq += 1
            data['utterance_id'] = self._utterance_seq
        data['speech_final'] = speech_final
        await self._send_json("transcript_update", data)

        if not transcript:
            return

        # Only interviewer speech triggers an answer. Candidate speech is kept
        # in context as the user's own response.
        if role == "candidate":
            if is_final:
                self._last_final_role = "candidate"
                if self.llm_manager:
                    self.llm_manager.process_candidate_response(transcript)
            return

        if is_final:
            # Every final segment is appended; a real pause is what marks the
            # end of the question. Deepgram emits speech_final at commas and
            # periods too, so answering there produced one bubble per sentence.
            self.transcript_buffer = (self.transcript_buffer + " " + transcript).strip()
            self.last_question = self.transcript_buffer
            if role == "interviewer":
                self._last_final_role = role
                delay = self._settle_delay_for(self.transcript_buffer)
                if not self.state.get("auto_mode_enabled", True):
                    return
                if delay is None:
                    # Bare statement: likely mid-monologue. Wait for the rest.
                    if self.silence_timer and not self.silence_timer.done():
                        self.silence_timer.cancel()
                        self.silence_timer = None
                    return
                # Only one timer exists. Every new final pushes it forward, so
                # a multi-sentence question becomes one prompt and one answer.
                self._restart_answer_timer(delay)
        else:
            # Interim results are display-only.
            return

    # Leading words that make an utterance a request rather than narration.
    _PROMPT_CUES = (
        "what", "why", "how", "when", "where", "who", "which", "whose",
        "can", "could", "would", "should", "will", "shall", "do", "does",
        "did", "are", "is", "was", "were", "have", "has", "had",
        "tell", "explain", "describe", "walk", "talk", "give", "write",
        "implement", "design", "build", "create", "code", "solve", "find",
        "return", "given", "suppose", "imagine", "consider", "compare",
        "contrast", "define", "discuss", "calculate", "derive", "prove",
        "optimize", "debug", "refactor", "review", "reverse", "sort",
        "merge", "insert", "delete", "search", "traverse", "analyze",
        "list", "name", "state", "outline", "summarize",
    )
    _PROMPT_PHRASES = (
        "tell me about", "walk me through", "talk about", "your experience",
        "have you", "why should", "how would", "what would", "can you",
    )
    _FILLERS = frozenset({
        "so", "okay", "ok", "now", "great", "alright", "well", "next",
        "and", "but", "then", "also", "good", "cool", "sure", "yeah",
        "yes", "um", "uh", "like", "just", "right",
    })

    @classmethod
    def _settle_delay_for(cls, text: str) -> Optional[float]:
        """Seconds to wait before answering, or None if this is not a prompt.

        The timers here are safety nets, not the primary trigger: Deepgram's
        UtteranceEnd normally fires a real ~1 s pause and shortens this window
        further. The question mark is a strong end-of-question signal, so it
        answers almost immediately; a bare statement waits for the monologue
        to continue.
        """
        cleaned = (text or "").strip()
        if not cleaned:
            return None
        if not cls._looks_like_prompt(cleaned):
            return None
        if cleaned.endswith("?"):
            return max(0.3, settings.FAST_ANSWER_MS / 1000.0)
        return max(0.8, settings.INSTRUCTION_SETTLE_MS / 1000.0)

    @classmethod
    def _looks_like_prompt(cls, text: str) -> bool:
        """True for a question or an interview instruction.

        Background audio (a video, a story, a call on hold) is transcribed
        too. Answering every declarative sentence produced confident answers
        to fiction; only prompts should reach the model.
        """
        cleaned = (text or "").strip()
        if not cleaned:
            return False
        # A one-word reaction ("What?", "Why?") is not a question to answer.
        if len(cleaned.split()) < 2:
            return False
        if "?" in cleaned:
            return True
        lowered = cleaned.lower().replace("’", "'")
        if any(phrase in lowered for phrase in cls._PROMPT_PHRASES):
            return True
        return cls._starts_like_prompt(lowered)

    @classmethod
    def _starts_like_prompt(cls, lowered: str) -> bool:
        """True when any clause opens on a cue word after filler words.

        "So, tell me about yourself" is a prompt; "But with time, they..."
        is not. The first real word of each clause decides.
        """
        for clause in re.split(r"[.!?;]", lowered):
            for word in clause.replace(",", " ").split():
                if word in cls._FILLERS:
                    continue
                if word.split("'")[0] in cls._PROMPT_CUES:
                    return True
                break
        return False

    async def on_speech_started(self, _payload=None):
        """Speech resumed.

        The answer timer is rescheduled by every final segment, so a following
        sentence already pushes it out. Cancelling here would let background
        noise on the mic block the pending question from ever being answered.
        """
        return

    async def on_utterance_end(self, _payload=None):
        """Deepgram saw a real pause: answer now, do not wait out the settle net.

        The sentence-level timer exists only in case this event is dropped.
        When it arrives, it is the authoritative end of the question, so a
        pending wait is shortened instead of left to run.
        """
        if self.state.get("is_universally_muted"):
            return
        if not self.transcript_buffer:
            return
        if self._last_final_role != "interviewer":
            return
        if not self.state.get("auto_mode_enabled", True):
            return
        if not self._looks_like_prompt(self.transcript_buffer):
            return

        self._restart_answer_timer(
            max(0.1, settings.UTTERANCE_END_SETTLE_MS / 1000.0)
        )

    def _restart_answer_timer(self, delay: float):
        if (self.silence_timer and not self.silence_timer.done()
                and not self.silence_timer.cancelled()):
            self.silence_timer.cancel()

        async def delayed_processing():
            try:
                await asyncio.sleep(max(0.05, delay))
                await self._process_aggregated_transcript()
            except asyncio.CancelledError:
                return

        self.silence_timer = asyncio.create_task(delayed_processing())

    async def _start_native_audio(self, channels=1):
        """Starts backend mic + loopback capture so the browser stays prompt-free.

        Falls back silently to the browser capture path when native capture is
        unavailable; the client tells the user which path is live.
        """
        if not self.stt_manager:
            return
        # A duplicate start_interview (or a resume) must not leave two mixer
        # threads streaming into the same socket.
        self._stop_native_audio()
        try:
            from services.audio_capture import NativeAudioCapture
            stt = self.stt_manager
            loop = asyncio.get_running_loop()
            capture = NativeAudioCapture(
                send_audio=stt.send_audio,
                get_state=lambda: self.state,
                loop=loop,
                channels=channels,
            )
            capture.start(mic_index=self.state.get("native_mic_index"))
        except Exception as exc:
            self.audio_capture = None
            self.native_audio_active = False
            self.state["native_channels"] = 1
            print(f"⚠️ Session {self.session_id}: native audio unavailable, "
                  f"falling back to browser capture: {exc}")
            try:
                await self.stt_manager.set_channels(1)
            except Exception as switch_err:
                print(f"⚠️ Could not switch STT back to mono: {switch_err}")
            await self._send_json("native_audio_status", {
                "active": False,
                "reason": str(exc),
            })
            return
        self.state["native_channels"] = channels
        self.audio_capture = capture
        self.native_audio_active = True
        await self._send_json("native_audio_status", {
            "active": True,
            "reason": "mic + system loopback captured natively (no permission prompts)",
        })
        print(f"Session {self.session_id}: native audio capture active.")

    def _stop_native_audio(self):
        if self.audio_capture is not None:
            try:
                self.audio_capture.stop()
            except Exception as exc:
                print(f"⚠️ Session {self.session_id}: audio capture stop failed: {exc}")
        self.audio_capture = None
        self.native_audio_active = False

    async def _set_capture_paused(self, paused: bool):
        """Stop or restart STT and native capture as one unit.

        Paused means no audio reaches Deepgram: universal mute (vision mode,
        Alt+Pause) and a disconnected client both land here. An open socket
        with no audio is closed by Deepgram after ~10 s and then logs a
        traceback per send, so the socket is closed instead of idled.
        """
        if paused:
            self._stop_native_audio()
            if self.stt_manager:
                try:
                    await self.stt_manager.finish()
                except Exception as exc:
                    print(f"⚠️ Session {self.session_id}: STT pause failed: {exc}")
            if (self.silence_timer and not self.silence_timer.done()
                and not self.silence_timer.cancelled()):
                self.silence_timer.cancel()
            self.silence_timer = None
            return

        if not self.is_active or self.stt_manager is None:
            return
        if not self.stt_manager.is_connected:
            try:
                self.stt_manager.stop_event.clear()
                await self.stt_manager.start()
            except Exception as exc:
                print(f"⚠️ Session {self.session_id}: STT resume failed: {exc}")
        if not self.native_audio_active:
            channels = self.state.get("native_channels", 1)
            await self._start_native_audio(channels=channels)

    async def pause_media(self):
        """Stop capture/STT while no client is connected."""
        if not self.is_active and not self.native_audio_active:
            # Already cleaned up: end_interview closes both, then the socket
            # disconnect calls this. Do not close the STT manager twice.
            return
        await self._set_capture_paused(True)

    async def resume_media(self):
        """Restart capture after a client reconnects to a live session."""
        if self.state.get("is_universally_muted", False):
            await self._set_capture_paused(True)
            return
        await self._set_capture_paused(False)

    async def cleanup(self):
        """Cleans up resources for the session."""
        self._stop_native_audio()
        if self.stt_manager:
            await self.stt_manager.finish()
        if (self.silence_timer and not self.silence_timer.done()
                and not self.silence_timer.cancelled()):
            self.silence_timer.cancel()
        self.is_active = False
        print(f"Session {self.session_id} cleaned up.")


class SessionManager:
    """
    Manages all active interview sessions.
    Includes TTL-based cleanup for stale sessions.
    """
    def __init__(self):
        self.active_sessions: Dict[str, InterviewSession] = {}
        self._cleanup_task: Optional[asyncio.Task] = None

    def create_session(self) -> InterviewSession:
        """Creates a new, unique interview session."""
        session_id = str(uuid.uuid4())
        session = InterviewSession(session_id)
        self.active_sessions[session_id] = session
        print(f"Created new session: {session_id} (total active: {len(self.active_sessions)})")
        return session

    def get_session(self, session_id: str) -> Optional[InterviewSession]:
        """Retrieves an existing session by its ID."""
        session = self.active_sessions.get(session_id)
        if session:
            session._touch()
        return session

    def remove_session(self, session_id: str):
        """Removes a session and cleans up its resources."""
        if session_id in self.active_sessions:
            del self.active_sessions[session_id]
            print(f"Removed session: {session_id} (remaining: {len(self.active_sessions)})")

    def start_cleanup_task(self):
        """Start the background cleanup task for stale sessions."""
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(self._cleanup_loop())
            print("🧹 Session cleanup task started (checks every 5 minutes)")

    async def _cleanup_loop(self):
        """Periodically clean up stale sessions."""
        while True:
            await asyncio.sleep(300)  # Check every 5 minutes
            await self._cleanup_stale_sessions()

    async def _cleanup_stale_sessions(self):
        """Remove sessions that have been inactive and disconnected for too long."""
        now = time.time()
        stale_ids = []
        
        for sid, session in self.active_sessions.items():
            if session.websocket is None:
                idle_time = now - session.last_activity_time
                if idle_time > SESSION_TTL_SECONDS:
                    stale_ids.append(sid)
        
        for sid in stale_ids:
            session = self.active_sessions.get(sid)
            if session:
                try:
                    await session.cleanup()
                except Exception as e:
                    print(f"⚠️ Error cleaning up stale session {sid}: {e}")
                del self.active_sessions[sid]
                print(f"🧹 Cleaned up stale session: {sid} (remaining: {len(self.active_sessions)})")
        
        if stale_ids:
            print(f"🧹 Cleaned up {len(stale_ids)} stale session(s)")

# Create a single, global instance of the SessionManager
session_manager = SessionManager()