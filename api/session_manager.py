import uuid
import asyncio
import base64
import time
from typing import Dict, Optional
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
        self.state: Dict[str, any] = {
            "is_muted": False,
            "process_all_speakers": True,
            "is_universally_muted": False,
            "response_mode": "detailed",
            "answer_mode": "automatic",
            "auto_mode_enabled": True,
        }
        self.transcript_buffer: str = ""
        self.last_question: str = ""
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
        is_valid = await verify_deepgram_api_key()
        print(f"⬅️ [BACKEND] Sending 'api_key_status' for Deepgram. Valid: {is_valid}")
        await self._send_json("api_key_status", {"service": "deepgram", "valid": is_valid})

    async def handle_start_interview(self, payload: dict):
        """Handles the 'start_interview' message."""
        self._touch()
        print(f"🎬 Session {self.session_id}: Starting interview...")
        try:
            self._speaker_roles = {}
            self.transcript_buffer = ""
            primary_provider_config = payload.get('aiProvider')
            secondary_provider_config = payload.get('aiSecondaryProvider')
            primary_vision_config = payload.get('visionProvider')
            secondary_vision_config = payload.get('visionSecondaryProvider')
            onboarding_context = payload.get('onboardingData', {})
            
            self.state["is_muted"] = payload.get('is_muted', False)
            self.state["process_all_speakers"] = payload.get('process_all_speakers', True)
            self.state["is_universally_muted"] = payload.get('is_universally_muted', False)
            self.state["response_mode"] = payload.get('response_mode', 'detailed')
            self.state["answer_mode"] = payload.get('answer_mode', 'automatic')
            self.state["auto_mode_enabled"] = payload.get('auto_mode_enabled', True)
            native_index = payload.get('nativeMicIndex')
            self.state["native_mic_index"] = int(native_index) if native_index is not None else None

            health_results = await self.initialize_managers(primary_provider_config, secondary_provider_config, primary_vision_config, secondary_vision_config, onboarding_context)
            await self._start_native_audio()
            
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
        if 'processAllSpeakers' in payload:
            self.state["process_all_speakers"] = payload['processAllSpeakers']
        if 'isUniversallyMuted' in payload:
            self.state["is_universally_muted"] = payload['isUniversallyMuted']
        if 'isMicMuted' in payload:
            self.state["is_muted"] = payload['isMicMuted']
        if 'responseMode' in payload:
            self.state["response_mode"] = payload['responseMode']
        if 'autoModeEnabled' in payload:
            self.state["auto_mode_enabled"] = payload['autoModeEnabled']
        if 'answerMode' in payload:
            self.state["answer_mode"] = payload['answerMode']
        await self._send_json("config_updated", self.state)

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
                await self._send_json("vision_analysis_result", {
                    "success": False,
                    "error": "Vision provider configuration missing"
                })
                return
            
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
            
            print(f"✅ Session {self.session_id}: Vision analysis completed successfully")
            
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
        if self.silence_timer:
            self.silence_timer.cancel()
        
        if self.llm_manager:
            self.llm_manager.reset_context()

        await self._send_json("session_reset_complete", {"status": "ok"})
        print(f"✅ Session {self.session_id}: Context has been reset.")

    async def initialize_managers(self, primary_provider_config, secondary_provider_config, primary_vision_config, secondary_vision_config, onboarding_context):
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
        self.stt_manager = DeepgramManager(self.on_transcript, user_languages)
        await self.stt_manager.start()
        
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

        if self._answer_lock.locked():
            print(f"⏳ Session {self.session_id}: waiting for the previous answer to finish")

        async with self._answer_lock:
            try:
                await self._send_json("ai_processing_started", {"question": question, "source": source})

                async def stream_callback(chunk: str, chunk_type: str):
                    return await self._send_json("ai_answer_chunk", {"chunk": chunk, "chunk_type": chunk_type})

                answer, result_info = await self.llm_manager.get_ai_answer(
                    question, stream_callback, response_style=self.state.get("response_mode")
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

    async def _process_aggregated_transcript(self):
        """Processes the buffered transcript after a period of silence."""
        if not self.transcript_buffer:
            return

        transcript = self.transcript_buffer
        self.transcript_buffer = ""

        print(f"✅ Silence detected. Processing transcript for session {self.session_id}: {transcript}")
        if not self.llm_manager or not self.websocket:
            return

        if not self.state.get("auto_mode_enabled", True):
            print(f"⏸️ Auto mode disabled - storing transcript without answering")
            self.last_question = transcript
            return
        await self._answer_question(transcript, source="voice")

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
        role = self._role_for_speaker(data.get('speaker', 0))
        data['role'] = role
        await self._send_json("transcript_update", data)

        if not transcript:
            return

        # Only interviewer speech triggers an answer. Candidate speech is kept
        # in context as the user's own response.
        if role == "candidate":
            if is_final and self.llm_manager:
                self.llm_manager.process_candidate_response(transcript)
            return

        if not self.state.get("auto_mode_enabled", True):
            self.last_question = transcript if is_final else self.last_question
            return

        if self.silence_timer:
            self.silence_timer.cancel()

        async def delayed_processing():
            # Deepgram has already waited for the end of speech. Keep only a
            # short extra window for multiple final segments to be combined.
            await asyncio.sleep(settings.TRANSCRIPT_SETTLE_MS / 1000.0)
            await self._process_aggregated_transcript()

        self.silence_timer = asyncio.create_task(delayed_processing())

        if is_final:
            self.transcript_buffer = (self.transcript_buffer + " " + transcript).strip()

    async def _start_native_audio(self):
        """Starts backend mic + loopback capture so the browser stays prompt-free.

        Falls back silently to the browser capture path when native capture is
        unavailable; the client tells the user which path is live.
        """
        if not self.stt_manager:
            return
        try:
            from services.audio_capture import NativeAudioCapture
            stt = self.stt_manager
            loop = asyncio.get_running_loop()
            capture = NativeAudioCapture(
                send_audio=stt.send_audio,
                get_state=lambda: self.state,
                loop=loop,
            )
            capture.start(mic_index=self.state.get("native_mic_index"))
        except Exception as exc:
            self.audio_capture = None
            self.native_audio_active = False
            print(f"⚠️ Session {self.session_id}: native audio unavailable, "
                  f"falling back to browser capture: {exc}")
            await self._send_json("native_audio_status", {
                "active": False,
                "reason": str(exc),
            })
            return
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

    async def cleanup(self):
        """Cleans up resources for the session."""
        self._stop_native_audio()
        if self.stt_manager:
            await self.stt_manager.finish()
        if self.silence_timer and not self.silence_timer.done():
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