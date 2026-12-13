import os
import re
import base64
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/voice", tags=["ElevenLabs Voice Defender"])

ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")  # Rachel default


class ChallengeRequest(BaseModel):
    github_pr_diff_url: str


def extract_code_signals(diff_text: str) -> dict:
    """Extracts function names, file paths, and key state variables from a git diff."""
    files = re.findall(r"diff --git a/(.+?) b/", diff_text)
    added_lines = [
        line[1:].strip()
        for line in diff_text.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    funcs = re.findall(r"(?:def|function|async def|contract)\s+([a-zA-Z0-9_]+)", "\n".join(added_lines))
    return {
        "files": list(dict.fromkeys(files))[:3],
        "functions": list(dict.fromkeys(funcs))[:3],
        "added_count": len(added_lines),
    }


def generate_defense_questions(signals: dict) -> list[str]:
    target_file = signals["files"][0] if signals["files"] else "your modified module"
    target_func = signals["functions"][0] if signals["functions"] else "the core execution flow"
    return [
        f"Question 1: Walk me through the main state changes you introduced in {target_file} and why this approach prevents edge-case failures.",
        f"Question 2: How does {target_func} handle invalid inputs or adversarial callers without compromising system integrity?"
    ]


async def synthesize_elevenlabs_audio(text: str) -> str | None:
    """Returns base64-encoded MP3 audio from ElevenLabs when API key is configured."""
    if not ELEVENLABS_API_KEY:
        return None

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            headers={
                "xi-api-key": ELEVENLABS_API_KEY,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            },
            json={
                "text": text,
                "model_id": "eleven_turbo_v2_5",
                "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
            },
        )
        if resp.status_code != 200:
            raise HTTPException(status_code=502, detail="ElevenLabs synthesis failed")
        return base64.b64encode(resp.content).decode("utf-8")


@router.post("/challenge")
async def create_voice_challenge(req: ChallengeRequest):
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(req.github_pr_diff_url)
        if resp.status_code != 200:
            raise HTTPException(status_code=400, detail="Unable to fetch GitHub diff")
        diff_text = resp.text[:12000]

    signals = extract_code_signals(diff_text)
    questions = generate_defense_questions(signals)
    spoken_prompt = " ".join(questions)
    audio_b64 = await synthesize_elevenlabs_audio(spoken_prompt)

    return {
        "detected_files": signals["files"],
        "detected_functions": signals["functions"],
        "questions": questions,
        "audio_base64_mp3": audio_b64,
        "tts_mode": "elevenlabs_live" if audio_b64 else "text_fallback_ready",
    }