import asyncio
import httpx
from deepgram import (
    DeepgramClient,
    DeepgramClientOptions,
    LiveTranscriptionEvents,
    LiveOptions,
)
from core.config import settings

async def verify_deepgram_api_key():
    """
    Verifies the Deepgram API key by making a direct HTTP request.
    This is the most reliable method, independent of SDK changes.
    Returns True if the key is valid, False otherwise.
    """
    if not settings.DEEPGRAM_API_KEY:
        return False

    url = "https://api.deepgram.com/v1/projects"
    headers = {
        "Authorization": f"Token {settings.DEEPGRAM_API_KEY}"
    }

    try:
        # trust_env=False: a NO_PROXY entry such as "[::1]" is not a valid
        # httpx URL pattern and makes AsyncClient() raise InvalidURL before the
        # request is even attempted. The app talks to fixed provider hosts, so
        # environment proxy discovery is not wanted here.
        async with httpx.AsyncClient(trust_env=False, timeout=10.0) as client:
            response = await client.get(url, headers=headers)
            if response.status_code == 200:
                print("INFO: Deepgram API key is valid.")
                return True
            print(f"ERROR: Deepgram API key verification failed. Status: {response.status_code}, Response: {response.text}")
            return False
    except Exception as e:
        print(f"ERROR: Could not verify the Deepgram key: {type(e).__name__}: {e}")
        return False


class DeepgramManager:
    """
    Manages the connection to Deepgram for live transcription.
    """
    def __init__(self, transcript_callback, user_languages=None, channels=1,
                 utterance_end_callback=None, speech_started_callback=None):
        self.transcript_callback = transcript_callback
        self.utterance_end_callback = utterance_end_callback
        self.speech_started_callback = speech_started_callback
        self.dg_connection = None
        self.is_connected = False
        # 1 = diarize a mixed stream (browser fallback).
        # 2 = native capture: mic on channel 0, system loopback on channel 1.
        #     Separate channels are far more reliable than diarization for
        #     telling the candidate (mic) from the interviewer (loopback).
        self.channels = 2 if int(channels or 1) >= 2 else 1
        self.stop_event = asyncio.Event()
        self.user_languages = user_languages or []
        self._reconnect_attempts = 0
        self._max_reconnect_attempts = 5
        self._reconnect_base_delay = 1.0  # seconds
        # Only one reconnect loop may run. Deepgram can emit several errors and
        # then a close for the same failure; without this guard each event
        # spawned its own reconnect and every retry added another live socket.
        self._reconnect_task = None
        self._reconnecting = False
        
        # No buffering - process final results immediately for faster response
        
        # Setup Deepgram client
        config = DeepgramClientOptions(
            verbose=False,  # Disable verbose logging to reduce spam
            options={"keepalive": "true"}
        )
        self.deepgram = DeepgramClient(settings.DEEPGRAM_API_KEY, config)

    def get_programming_keyterms(self, user_languages=None):
        """
        Generate programming and technical keyterms for better speech recognition.
        Limited to 500 tokens as per Deepgram requirements.
        Prioritizes terms based on user's selected programming languages.
        """
        # Core programming concepts and algorithms
        keyterms = [
            # LeetCode and coding platforms
            "LeetCode", "leetcode", "LeetCode problem", "HackerRank", "CodeSignal", "Codility",
            "coding interview", "technical interview", "whiteboard", "online judge",
            
            # Common algorithm problems (with variations)
            "two sum", "2sum", "two-sum", "three sum", "3sum", "three-sum", 
            "four sum", "4sum", "four-sum", "valid parentheses", "merge intervals",
            "climbing stairs", "house robber", "coin change", "longest substring",
            "palindrome", "reverse linked list", "binary tree traversal",
            "binary search", "depth first search", "DFS", "breadth first search", "BFS",
            "dynamic programming", "DP", "greedy algorithm", "backtracking",
            "sliding window", "two pointers", "fast slow pointers",
            
            # Data structures
            "linked list", "binary tree", "binary search tree", "BST",
            "hash map", "hash table", "hash set", "array", "stack", "queue",
            "heap", "priority queue", "trie", "graph", "adjacency list",
            "adjacency matrix", "disjoint set", "union find",
            
            # Programming languages
            "Python", "Java", "JavaScript", "TypeScript", "C++", "C sharp",
            "Go", "Rust", "Swift", "Kotlin", "Scala", "Ruby", "PHP",
            
            # Common programming terms (with pronunciation variations)
            "algorithm", "algorithms", "complexity", "time complexity", "space complexity",
            "Big O", "big oh", "O of n", "O of log n", "O of n squared", "O of 1", "O one",
            "recursion", "recursive", "iteration", "iterative", "memoization", "tabulation",
            "optimization", "optimize", "brute force", "optimal solution", "suboptimal",
            "amortized", "worst case", "best case", "average case",
            
            # Technical interview terms
            "edge case", "corner case", "test case", "unit test",
            "refactor", "optimize", "debug", "runtime", "memory",
            "scalability", "performance", "bottleneck",
            
            # Common coding patterns
            "singleton", "factory", "observer", "decorator", "adapter",
            "strategy", "command", "facade", "proxy", "builder",
            
            # Database and system design
            "SQL", "NoSQL", "database", "schema", "index", "query",
            "JOIN", "LEFT JOIN", "INNER JOIN", "GROUP BY", "ORDER BY",
            "API", "REST", "GraphQL", "microservices", "monolith",
            "load balancer", "cache", "Redis", "MongoDB", "PostgreSQL",
            
            # Web development
            "React", "Angular", "Vue", "Node.js", "Express", "Django",
            "Flask", "Spring", "HTML", "CSS", "DOM", "JSON", "XML",
            "HTTP", "HTTPS", "GET", "POST", "PUT", "DELETE",
            
            # Common technical terms
            "variable", "function", "method", "class", "object", "instance",
            "inheritance", "polymorphism", "encapsulation", "abstraction",
            "interface", "abstract", "static", "final", "const", "let", "var",
            "async", "await", "promise", "callback", "closure", "scope",
            
            # Numbers and common values
            "zero", "one", "two", "three", "four", "five", "null", "undefined",
            "true", "false", "boolean", "integer", "string", "float", "double"
        ]
        
        # Prioritize keyterms based on user's selected languages
        prioritized_keyterms = []
        
        # Add user's selected languages first (higher priority)
        if user_languages:
            for lang in user_languages:
                lang_lower = lang.lower()
                # Add language-specific terms first
                if lang_lower == 'python':
                    prioritized_keyterms.extend(['Python', 'Django', 'Flask', 'pandas', 'numpy', 'pip', 'virtualenv'])
                elif lang_lower == 'java':
                    prioritized_keyterms.extend(['Java', 'Spring', 'Maven', 'Gradle', 'JVM', 'JDK', 'servlet'])
                elif lang_lower == 'javascript':
                    prioritized_keyterms.extend(['JavaScript', 'Node.js', 'React', 'Vue', 'Angular', 'npm', 'webpack'])
                elif lang_lower == 'typescript':
                    prioritized_keyterms.extend(['TypeScript', 'interface', 'type', 'generic', 'decorator'])
                elif lang_lower == 'c++':
                    prioritized_keyterms.extend(['C++', 'STL', 'vector', 'iterator', 'template', 'namespace'])
                elif lang_lower == 'sql':
                    prioritized_keyterms.extend(['SQL', 'SELECT', 'INSERT', 'UPDATE', 'DELETE', 'JOIN', 'WHERE'])
        
        # Add general programming terms
        prioritized_keyterms.extend(keyterms)
        
        # Remove duplicates while preserving order
        seen = set()
        final_keyterms = []
        for term in prioritized_keyterms:
            if term not in seen:
                seen.add(term)
                final_keyterms.append(term)
        
        # Join keyterms with proper URL encoding for multiple keyterms
        # Using space separation as recommended by Deepgram for phrase boosting
        # Limit to ensure we stay under 500 token limit (roughly 80-85 terms)
        keyterm_string = " ".join(final_keyterms[:85])  # Conservative limit to stay under 500 tokens
        
        print(f"🔧 Programming keyterms configured: {len(final_keyterms[:85])} terms")
        if user_languages:
            print(f"🎯 Prioritized for languages: {', '.join(user_languages)}")
        print(f"📝 Sample keyterms: {', '.join(final_keyterms[:10])}...")
        
        return keyterm_string

    def _live_options(self, programming_keyterms=None):
        """Deepgram options for a low-latency live session.

        utterance_end_ms is floored at 1000 by the API: a smaller value makes
        the server reject the websocket with HTTP 400, which the SDK swallows
        and reports as a closed socket. endpointing can go lower and is what
        actually decides how soon a sentence finalizes.
        """
        return LiveOptions(
            model="nova-3",
            language="en",
            smart_format=True,
            encoding="linear16",
            channels=self.channels,
            multichannel=self.channels > 1,
            sample_rate=48000,  # Pinned client-side by TARGET_SAMPLE_RATE in audio_handler.js
            # Multichannel already separates the voices; diarization is only
            # needed when both voices share one mixed browser stream.
            diarize=self.channels == 1,
            punctuate=True,
            utterance_end_ms=1000,    # API minimum; 700 is rejected outright
            endpointing=300,          # 0.3 s of silence closes the segment
            vad_events=True,
            interim_results=True,     # interim text shows while the speaker talks
            filler_words=False,       # cosmetic, and adds work to every result
            numerals=True,
            alternatives=1,
            keyterm=programming_keyterms,
        )

    async def start(self):
        """Starts the Deepgram transcription connection."""
        self.dg_connection = self.deepgram.listen.asynclive.v("1")
        
        self.dg_connection.on(LiveTranscriptionEvents.Open, self.on_open)
        self.dg_connection.on(LiveTranscriptionEvents.Transcript, self.on_message)
        self.dg_connection.on(LiveTranscriptionEvents.UtteranceEnd, self.on_utterance_end)
        self.dg_connection.on(LiveTranscriptionEvents.SpeechStarted, self.on_speech_started)
        self.dg_connection.on(LiveTranscriptionEvents.Error, self.on_error)
        self.dg_connection.on(LiveTranscriptionEvents.Close, self.on_close)

        # Generate programming and technical keyterms for better accuracy
        programming_keyterms = self.get_programming_keyterms(self.user_languages)
        options = self._live_options(programming_keyterms)

        try:
            await self.dg_connection.start(options)
            self.is_connected = True
            print("✅ Deepgram connection started successfully")
            return True
        except Exception as e:
            self.is_connected = False
            print(f"❌ ERROR: Could not start Deepgram connection: {e}")
            if not self._reconnecting:
                self._schedule_reconnect()
            return False

    async def set_channels(self, channels):
        """Switch between mono/diarized (1) and split stereo (2) input."""
        wanted = 2 if int(channels or 1) >= 2 else 1
        if wanted == self.channels:
            return
        self.channels = wanted
        if not (self.dg_connection and self.is_connected):
            return
        print(f"🎚️ Reopening Deepgram as {'stereo (mic + system)' if wanted == 2 else 'mono'}...")
        self.stop_event.set()
        try:
            await self.dg_connection.finish()
        except Exception as exc:
            print(f"⚠️ Deepgram channel switch close failed: {exc}")
        self.stop_event.clear()
        self.is_connected = False
        await self.start()

    def _schedule_reconnect(self):
        """Schedules the single reconnect loop, if one is not already running."""
        if self.stop_event.is_set() or self._reconnecting:
            return
        if self._reconnect_task is not None and not self._reconnect_task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No loop (interpreted call from a plain thread): nothing to retry on.
            return
        self._reconnect_task = loop.create_task(self._reconnect())

    async def _reconnect(self):
        """Reconnects to Deepgram with exponential backoff until it succeeds."""
        self._reconnecting = True
        try:
            while (not self.stop_event.is_set()
                   and self._reconnect_attempts < self._max_reconnect_attempts):
                self._reconnect_attempts += 1
                delay = self._reconnect_base_delay * (2 ** (self._reconnect_attempts - 1))
                print(f"🔄 Deepgram reconnect attempt {self._reconnect_attempts}/{self._max_reconnect_attempts} in {delay:.1f}s...")
                await asyncio.sleep(delay)

                if self.stop_event.is_set():
                    return

                # Drop the failed socket before opening a new one so a half-dead
                # connection cannot keep consuming audio in parallel.
                old = self.dg_connection
                if old is not None:
                    try:
                        await old.finish()
                    except Exception:
                        pass

                if await self.start():
                    print(f"✅ Deepgram reconnected after {self._reconnect_attempts} attempt(s)")
                    return

            if not self.stop_event.is_set():
                print(f"❌ Deepgram: max reconnect attempts ({self._max_reconnect_attempts}) "
                      f"reached. The session was rejected every time — check the key and "
                      f"the transcription options (a bad parameter returns HTTP 400).")
        finally:
            self._reconnecting = False
            self._reconnect_task = None

    async def on_open(self, *args, **kwargs):
        print("🔗 Deepgram connection opened")
        self.is_connected = True
        # Only a genuinely opened socket resets the backoff. The SDK swallows a
        # rejected handshake (HTTP 400) and still returns normally, so resetting
        # in start() made the loop retry forever with bad options.
        self._reconnect_attempts = 0

    async def on_message(self, *args, **kwargs):
        if self.stop_event.is_set():
            return
        
        try:
            result = kwargs['result']
            
            # Check if result has the expected structure and non-empty transcript
            if (hasattr(result, 'channel') and 
                hasattr(result.channel, 'alternatives') and 
                len(result.channel.alternatives) > 0):
                
                alternative = result.channel.alternatives[0]
                transcript = alternative.transcript
                
                if len(transcript.strip()) > 0:  # Only process non-empty transcripts
                    # Check if this is a final result or interim
                    is_final = getattr(result, 'is_final', True)
                    # In multichannel mode Deepgram returns the source channel in
                    # `channel_index` ([channel, total]) and does not diarize.
                    channel = 0
                    try:
                        channel_index = getattr(result, 'channel_index', None)
                        if isinstance(channel_index, (list, tuple)) and channel_index:
                            channel = int(channel_index[0])
                        else:
                            channel = int(getattr(result.channel, 'index', 0) or 0)
                    except (TypeError, ValueError, AttributeError):
                        channel = 0
                    # `speech_final` marks the end of an utterance. A final
                    # segment that is not speech-final is a partial sentence
                    # and must be concatenated before answering.
                    speech_final = bool(getattr(result, 'speech_final', False))

                    # Per-result logging is extremely noisy with interim results;
                    # keep it behind DEV_MODE so production logs stay readable.
                    if settings.DEV_MODE:
                        result_type = "FINAL" if is_final else "interim"
                        print(f"🔍 Deepgram result: {result_type}, channel={channel}, speech_final={speech_final}")

                    # Get speaker from words array (Deepgram's diarization format)
                    speaker = 0  # Fallback; the session maps speaker 0 to the first voice (interviewer)
                    
                    # Diarization is enabled, so per-word speaker labels are available.
                    # If they are missing for any reason, keep the speaker 0 fallback.
                    try:
                        if hasattr(alternative, 'words') and len(alternative.words) > 0:
                            # Use the speaker of the first word
                            first_word = alternative.words[0]
                            if hasattr(first_word, 'speaker') and first_word.speaker is not None:
                                speaker = first_word.speaker
                            elif hasattr(first_word, '__getitem__') and 'speaker' in first_word:
                                # Fallback: try to access speaker as dictionary key
                                speaker = first_word['speaker']
                    except (AttributeError, KeyError, IndexError):
                        # If any error occurs accessing speaker info, stick with default (speaker 0)
                        # This is expected when diarization is disabled
                        pass
                    
                    if is_final:
                        print(f"✅ FINAL RESULT: channel {channel}, speaker {speaker} - '{transcript.strip()}'")
                        await self.send_final_result(
                            speaker, transcript.strip(),
                            speech_final=speech_final, channel=channel,
                        )
                    else:
                        # Show interim results immediately for real-time feedback
                        if settings.DEV_MODE:
                            print(f"📝 TRANSCRIPT (interim): channel {channel}, speaker {speaker} - '{transcript.strip()}'")

                        # Send interim updates to client for real-time display
                        interim_data = {
                            "speaker": speaker,
                            "transcript": transcript.strip(),
                            "is_final": False,
                            "speech_final": False,
                            "channel": channel,
                        }
                        await self.transcript_callback(interim_data)
                        
        except Exception as e:
            print(f"❌ ERROR: Exception in transcript processing: {e}")

    # Removed buffering system - final results are now processed immediately

    async def send_final_result(self, speaker, transcript, speech_final=False, channel=0):
        """Send the final result to the callback."""
        print(f"📝 TRANSCRIPT (FINAL): channel {channel}, speaker {speaker} - '{transcript}'")
        
        transcript_data = {
            "speaker": speaker,
            "transcript": transcript,
            "is_final": True,
            "speech_final": speech_final,
            "channel": channel,
        }
        await self.transcript_callback(transcript_data)

    async def on_speech_started(self, *args, **kwargs):
        """Audio resumed: cancel a pending answer for the previous pause."""
        if self.stop_event.is_set() or self.speech_started_callback is None:
            return
        try:
            await self.speech_started_callback(kwargs.get("speech_started"))
        except Exception as exc:
            print(f"❌ ERROR: speech-started callback failed: {exc}")

    async def on_utterance_end(self, *args, **kwargs):
        """Deepgram saw a full 1 s gap in speech: the utterance is over."""
        if self.stop_event.is_set() or self.utterance_end_callback is None:
            return
        try:
            await self.utterance_end_callback(kwargs.get("utterance_end"))
        except Exception as exc:
            print(f"❌ ERROR: utterance-end callback failed: {exc}")

    async def on_error(self, *args, **kwargs):
        if self.stop_event.is_set():
            return
        error = kwargs.get('error', 'unknown')
        print(f"❌ Deepgram error: {error}")
        self.is_connected = False
        # Trigger auto-reconnect on error
        self._schedule_reconnect()

    async def on_close(self, *args, **kwargs):
        print("🔌 Deepgram connection closed")
        self.is_connected = False
        # Auto-reconnect if we didn't intentionally close
        if not self.stop_event.is_set():
            print("⚠️ Unexpected Deepgram close, attempting reconnect...")
            self._schedule_reconnect()

    async def send_audio(self, audio_chunk, source='unknown'):
        """Sends an audio chunk to Deepgram."""
        if not (self.is_connected and self.dg_connection and not self.stop_event.is_set()):
            return
        try:
            sent = await self.dg_connection.send(audio_chunk)
        except Exception as exc:
            # A closed socket raises on every 21 ms chunk. Mark disconnected
            # once and let the reconnect loop reopen it; do not flood the log.
            self.is_connected = False
            print(f"⚠️ Deepgram send failed ({type(exc).__name__}); scheduling reconnect")
            self._schedule_reconnect()
            return
        if sent is False:
            # The SDK logs the failure and returns False instead of raising.
            # Without this check every 21 ms chunk hits the dead socket and
            # prints another traceback. One transition, then the reconnect loop.
            self.is_connected = False
            print("⚠️ Deepgram socket closed; scheduling reconnect")
            self._schedule_reconnect()

    async def finish(self):
        """Signals the connection to close and finishes it."""
        print("🛑 Closing Deepgram connection...")
        self.stop_event.set()
        task = self._reconnect_task
        if task is not None and not task.done():
            task.cancel()
        self._reconnect_task = None
        self.is_connected = False
        
        if self.dg_connection:
            await self.dg_connection.finish()
            print("✅ Deepgram connection closed successfully")