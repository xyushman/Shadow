import asyncio
import orjson
import aiofiles
import base64
import io
from pathlib import Path
from fastapi import APIRouter, HTTPException
from PIL import ImageGrab
from pydantic import BaseModel
from core.config import settings
from core.key_utils import resolve_provider_keys
from core.paths import config_path, resource_path
import window_manager
from services.llm_service import verify_provider_detail
from services.vision_service import verify_vision_provider_connection
from core.env_utils import env_manager
import shutil

router = APIRouter()


def _providers_file() -> Path:
    """Writable provider config (next to the .exe in a frozen build)."""
    return config_path("ai_providers.json")


def _ensure_providers_file() -> bool:
    """Seed the writable provider config from the bundled template if missing."""
    target = _providers_file()
    if target.exists():
        return True
    template = resource_path("ai_providers.example.json")
    if not template.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template, target)
    return True


def _grab_screen_data_url() -> str:
    """Synchronous GDI capture; callers must run this off the event loop."""
    img = ImageGrab.grab(all_screens=False)
    max_edge = 1920
    w, h = img.size
    if max(w, h) > max_edge:
        scale = max_edge / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=80)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _grab_screen_signature() -> list:
    """Tiny grayscale fingerprint; callers must run this off the event loop."""
    img = ImageGrab.grab(all_screens=False).convert("L").resize((24, 14))
    return list(img.getdata())


def _read_clipboard_text() -> str:
    """Clipboard access is STA-bound, so initialise COM on this worker thread."""
    import pythoncom
    import win32clipboard

    text = ""
    pythoncom.CoInitialize()
    clipboard_open = False
    try:
        win32clipboard.OpenClipboard()
        clipboard_open = True
        if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
            text = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT) or ""
        elif win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_TEXT):
            raw = win32clipboard.GetClipboardData(win32clipboard.CF_TEXT)
            text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    finally:
        if clipboard_open:
            win32clipboard.CloseClipboard()
        pythoncom.CoUninitialize()
    return text


def _list_audio_devices() -> dict:
    """Synchronous WASAPI device enumeration; offloaded from the event loop.

    Windows exposes the same microphone through MME, DirectSound and WASAPI.
    Showing all three makes the pre-flight dropdown contain three identical
    names, and native capture can only open the WASAPI index anyway. Prefer
    the WASAPI host API; fall back to every input device when WASAPI is
    unavailable.
    """
    import pyaudiowpatch as pyaudio

    devices = []
    pa = pyaudio.PyAudio()

    def _wasapi_host_index():
        wasapi_type = getattr(pyaudio, "paWASAPI", 13)
        for host_index in range(pa.get_host_api_count()):
            try:
                if pa.get_host_api_info_by_index(host_index).get("type") == wasapi_type:
                    return host_index
            except Exception:
                continue
        return None

    wasapi_host = _wasapi_host_index()

    def _collect(wasapi_only: bool):
        found = []
        for idx in range(pa.get_device_count()):
            try:
                info = pa.get_device_info_by_index(idx)
            except Exception:
                continue
            if info.get("maxInputChannels", 0) <= 0 or info.get("isLoopbackDevice"):
                continue
            if wasapi_only and info.get("hostApi") != wasapi_host:
                continue
            found.append({
                "index": idx,
                "name": info.get("name", f"Device {idx}"),
                "defaultRate": int(round(info.get("defaultSampleRate", 48000))),
            })
        return found

    try:
        devices = _collect(wasapi_only=True) or _collect(wasapi_only=False)
        default_idx = None
        if wasapi_host is not None and devices and devices[0].get("index") is not None:
            # Match the default named by the WASAPI host itself.
            try:
                default_idx = pa.get_host_api_info_by_index(wasapi_host).get("defaultInputDevice")
            except Exception:
                default_idx = None
        if default_idx not in {d["index"] for d in devices}:
            try:
                default_idx = pa.get_default_input_device_info().get("index")
            except Exception:
                default_idx = devices[0]["index"] if devices else None
        if default_idx not in {d["index"] for d in devices}:
            default_idx = devices[0]["index"] if devices else None
    finally:
        pa.terminate()
    if not devices:
        raise HTTPException(status_code=500, detail="No input devices found")

    # Last-line duplicate guard for drivers that expose the same endpoint
    # twice. Keep the first (WASAPI) occurrence and the default device.
    unique = []
    seen = set()
    for device in devices:
        key = (device["name"].strip().lower(), device["defaultRate"])
        if key in seen and device["index"] != default_idx:
            continue
        seen.add(key)
        device["isDefault"] = device["index"] == default_idx
        unique.append(device)

    return {"devices": unique, "defaultIndex": default_idx}

class TransparencyRequest(BaseModel):
    transparency: float  # 0.0 to 1.0

class TransparencyPercentRequest(BaseModel):
    percent: int  # 0 to 100

class ProviderVerifyRequest(BaseModel):
    name: str
    model: str

class SaveProvidersRequest(BaseModel):
    providers: list

class SaveKeyRequest(BaseModel):
    key: str

@router.get("/api/config")
async def get_config():
    """
    Returns frontend configuration values including DEV_MODE.
    This allows JavaScript to access centralized config values.
    """
    return {
        "DEV_MODE": settings.DEV_MODE,
        "LOG_LEVEL": settings.LOG_LEVEL,
        "CAPTURE_PROTECTION_ENABLED": not settings.DEV_MODE
    }

@router.get("/api/ai-providers")
async def get_ai_providers():
    """
    Reads the ai_providers.json file and returns a list of providers
    to the frontend, excluding sensitive API keys.
    """
    try:
        if not _ensure_providers_file():
            raise HTTPException(status_code=404, detail="ai_providers.json and example not found")

        async with aiofiles.open(_providers_file(), "rb") as f:
            file_content = await f.read()
            providers = orjson.loads(file_content)
        
        # Sanitize the data before sending to the client
        client_safe_providers = [
            {
                "name": p.get("name"),
                "models": p.get("models", []),
                "visionModels": p.get("visionModels", []),
                "supportsVision": p.get("supportsVision", False),
                # Images this provider accepts in a single request. The
                # screenshot queue caps itself to this so a batch is never
                # assembled that the selected vision model will reject.
                "maxImages": p.get("maxImages"),
                "defaultPrimary": p.get("defaultPrimary", False),
                "defaultSecondary": p.get("defaultSecondary", False),
                "defaultVisionPrimary": p.get("defaultVisionPrimary", False),
                "defaultVisionSecondary": p.get("defaultVisionSecondary", False),
                "defaultModel": p.get("defaultModel"),
                "defaultVisionModel": p.get("defaultVisionModel"),
                # Keep legacy default for backward compatibility
                "default": p.get("defaultPrimary", False)
            }
            for p in providers
        ]
        return client_safe_providers
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="ai_providers.json not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading provider config: {e}")

@router.get("/api/ai-providers/full")
async def get_ai_providers_full():
    """
    Returns the full ai_providers.json INCLUDING API keys.
    Used for the advanced configuration UI.
    """
    try:
        if not _ensure_providers_file():
            return []

        async with aiofiles.open(_providers_file(), "rb") as f:
            file_content = await f.read()
            return orjson.loads(file_content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading full provider config: {e}")

@router.post("/api/save-ai-providers")
async def save_ai_providers(request: SaveProvidersRequest):
    """Saves the full provider configuration to ai_providers.json."""
    try:
        target = _providers_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(target, "wb") as f:
            await f.write(orjson.dumps(request.providers, option=orjson.OPT_INDENT_2))
        return {"success": True, "message": "AI Providers saved successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving provider config: {e}")

@router.get("/api/deepgram-key")
async def get_deepgram_key():
    """Retrieves the current DEEPGRAM_API_KEY from .env."""
    key = env_manager.get_value("DEEPGRAM_API_KEY")
    return {"key": key or ""}

@router.post("/api/save-deepgram-key")
async def save_deepgram_key(request: SaveKeyRequest):
    """Updates the DEEPGRAM_API_KEY in the .env file."""
    try:
        success = env_manager.update_key("DEEPGRAM_API_KEY", request.key)
        if success:
            return {"success": True, "message": "Deepgram API key saved successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to update .env file")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error saving Deepgram key: {e}")

@router.post("/api/verify-provider")
async def verify_ai_provider(request: ProviderVerifyRequest):
    """
    Verifies a connection to the selected AI provider.
    Tries all available apiKeys if the first one fails.
    """
    try:
        async with aiofiles.open(_providers_file(), "rb") as f:
            file_content = await f.read()
            providers = orjson.loads(file_content)
        
        provider_config = next((p for p in providers if p.get("name") == request.name), None)

        if not provider_config:
            raise HTTPException(status_code=404, detail=f"Provider '{request.name}' not found.")

        # Get all usable keys (blank/placeholder entries filtered out)
        api_keys = resolve_provider_keys(provider_config)
        if not api_keys:
            print(f"⚠️ No usable API key configured for {request.name}")
            return {"success": False, "error": "No API key configured for this provider."}

        # Try each key until one works
        last_result = {"success": False, "reason": "no_keys"}
        for i, key in enumerate(api_keys):
            last_result = await verify_provider_detail(
                base_url=provider_config.get("baseURL"),
                api_key=key,
                model_name=request.model
            )
            if last_result.get("success"):
                return {"success": True, "working_key": i + 1, "total_keys": len(api_keys)}
            print(f"⚠️ Key {i+1}/{len(api_keys)} failed for {request.name}, trying next...")

        return {"success": False, "total_keys": len(api_keys), **{
            k: v for k, v in last_result.items() if k != "success"
        }}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to verify provider: {e}")

@router.post("/api/verify-vision-provider")
async def verify_vision_ai_provider(request: ProviderVerifyRequest):
    """
    Verifies a connection to the selected vision AI provider.
    Tries all available apiKeys if the first one fails.
    """
    try:
        async with aiofiles.open(_providers_file(), "rb") as f:
            file_content = await f.read()
            providers = orjson.loads(file_content)
        
        provider_config = next((p for p in providers if p.get("name") == request.name), None)

        if not provider_config:
            raise HTTPException(status_code=404, detail=f"Provider '{request.name}' not found.")

        if not provider_config.get("supportsVision", False):
            raise HTTPException(status_code=400, detail=f"Provider '{request.name}' does not support vision.")

        # Check if model exists in visionModels and extract model config (handle both string and object formats)
        vision_models = provider_config.get("visionModels", [])
        model_config = None
        
        for vision_model in vision_models:
            if isinstance(vision_model, str) and vision_model == request.model:
                model_config = {"modelName": vision_model}  # Normalize to dict
                break
            elif isinstance(vision_model, dict) and vision_model.get("modelName") == request.model:
                model_config = vision_model
                break
        
        if not model_config:
            raise HTTPException(status_code=400, detail=f"Model '{request.model}' is not a vision model for '{request.name}'.")

        # Get all usable keys (blank/placeholder entries filtered out)
        api_keys = resolve_provider_keys(provider_config)
        if not api_keys:
            print(f"⚠️ No usable vision API key configured for {request.name}")
            return {"success": False, "error": "No API key configured for this provider."}

        # Try each key until one works
        for i, key in enumerate(api_keys):
            is_valid = await verify_vision_provider_connection(
                base_url=provider_config.get("baseURL"),
                api_key=key,
                model_name=request.model,
                request_params=model_config.get("requestParams")
            )
            if is_valid:
                return {"success": True, "working_key": i + 1, "total_keys": len(api_keys)}
            print(f"⚠️ Vision key {i+1}/{len(api_keys)} failed for {request.name}, trying next...")
        
        return {"success": False}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to verify vision provider: {e}")

@router.get("/api/capture-screen")
async def capture_screen():
    """Capture the primary screen and return a JPEG data URL (no browser permission needed)."""
    try:
        data_url = await asyncio.to_thread(_grab_screen_data_url)
        return {"success": True, "dataUrl": data_url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Screen capture failed: {e}")

@router.get("/api/native-audio")
async def native_audio_status():
    """Reports whether the backend can capture audio itself (zero permission prompts)."""
    from services.audio_capture import probe_native_audio
    return await asyncio.to_thread(probe_native_audio)


@router.get("/api/native-audio/devices")
async def native_audio_devices():
    """Lists input devices so the mic dropdown can be filled without getUserMedia."""
    try:
        return await asyncio.to_thread(_list_audio_devices)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Audio device list failed: {e}")


@router.get("/api/clipboard")
async def read_clipboard():
    """Reads the current clipboard text (no browser permission needed)."""
    try:
        text = await asyncio.to_thread(_read_clipboard_text)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Clipboard read failed: {e}")
    return {"success": True, "text": text}


@router.get("/api/screen-signature")
async def screen_signature():
    """Tiny grayscale fingerprint of the screen for cheap question-change detection."""
    try:
        grid = await asyncio.to_thread(_grab_screen_signature)
        return {"success": True, "grid": grid}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Screen signature failed: {e}")


@router.get("/api/transparency")
async def get_transparency():
    """Get current window transparency information"""
    return window_manager.get_transparency_info()

@router.post("/api/transparency")
async def set_transparency(request: TransparencyRequest):
    """Set window transparency (0.0 = transparent, 1.0 = opaque)"""
    success = window_manager.set_app_transparency(request.transparency)
    if success:
        return {
            "success": True,
            "transparency": request.transparency,
            "message": f"Transparency set to {request.transparency*100:.0f}%"
        }
    else:
        raise HTTPException(status_code=400, detail="Failed to set transparency")

@router.post("/api/transparency/percent")
async def set_transparency_percent(request: TransparencyPercentRequest):
    """Set window transparency as percentage (0 = transparent, 100 = opaque)"""
    success = window_manager.set_app_transparency_percent(request.percent)
    if success:
        return {
            "success": True,
            "percent": request.percent,
            "transparency": request.percent / 100.0,
            "message": f"Transparency set to {request.percent}%"
        }
    else:
        raise HTTPException(status_code=400, detail="Failed to set transparency")

@router.post("/api/transparency/presets/transparent")
async def make_transparent():
    """Make window 60% transparent (40% opacity) - good for interviews"""
    success = window_manager.make_app_transparent()
    if success:
        return {"success": True, "message": "Window set to interview mode (40% opacity)"}
    else:
        raise HTTPException(status_code=400, detail="Failed to set transparency")

@router.post("/api/transparency/presets/semi-transparent")
async def make_semi_transparent():
    """Make window semi-transparent (70% opacity)"""
    success = window_manager.make_app_semi_transparent()
    if success:
        return {"success": True, "message": "Window set to semi-transparent (70% opacity)"}
    else:
        raise HTTPException(status_code=400, detail="Failed to set transparency")

@router.post("/api/transparency/presets/opaque")
async def make_opaque():
    """Make window fully opaque (100% opacity)"""
    success = window_manager.make_app_opaque()
    if success:
        return {"success": True, "message": "Window set to opaque (100% opacity)"}
    else:
        raise HTTPException(status_code=400, detail="Failed to set transparency")

