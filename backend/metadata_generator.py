"""Generate a vertical Shorts thumbnail and platform-ready metadata for a rendered video.

Runs once the final 1080x1920 Short exists:
  1. Extract the peak-action frame with FFmpeg.
  2. Ask a vision LLM (Gemini 2.5 Flash, or GPT-4o-mini) for a thumbnail hook,
     YouTube Shorts title and description, Instagram caption and hashtags.
     A rule-based generator is used when no key is configured or the call fails.
  3. Style the frame into a 1080x1920 JPEG cover with Pillow and upload it to R2.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import boto3
import requests
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFont, ImageOps

log = logging.getLogger(__name__)

THUMB_W = 1080
THUMB_H = 1920
JPEG_QUALITY = 92

FONT_CANDIDATES = [
    os.getenv("THUMB_FONT_PATH", "/app/assets/fonts/pricedown.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
HOOK_FILL = (255, 214, 0)
HOOK_STROKE = (0, 0, 0)
HOOK_MAX_WORDS = 4
HOOK_MAX_LINES = 3
HOOK_CENTER_Y_RATIO = 0.36
HOOK_LINE_GAP = 12

TITLE_MAX_CHARS = 55
SHORTS_SUFFIX = " #Shorts"
HASHTAG_COUNT = 10

BASE_HASHTAGS = [
    "#GTA6", "#GTAV", "#GamingShorts", "#ViceCity", "#GTAOnline",
    "#GamingClips", "#Shorts", "#Gaming", "#GTA", "#ReelsGaming",
]

SYSTEM_PROMPT = """You are a viral gaming content strategist specializing in GTA 6, YouTube Shorts, and Instagram Reels.
Based on the gameplay screenshot and transcript, generate:
1. "thumb_hook": A 2-4 word all-caps hook for the thumbnail cover.
2. "yt_title": A curiosity-driven YouTube Shorts title under 55 characters (include #Shorts).
3. "yt_description": A 2-sentence engaging description with relevant keywords.
4. "ig_caption": A punchy Instagram Reels hook caption with a call-to-action question to boost comments.
5. "hashtags": An array of 10 high-reach gaming/GTA tags (e.g. ["#GTA6", "#GTAV", "#GamingShorts", "#ViceCity", ...]).
Return ONLY valid JSON."""

USER_PROMPT_TEMPLATE = "Transcript: {transcript}\nTheme prompt: {theme}"

REQUIRED_LLM_KEYS = ("thumb_hook", "yt_title", "yt_description", "ig_caption", "hashtags")

KEYWORD_HOOKS: list[tuple[tuple[str, ...], list[str]]] = [
    (("escape", "chase", "cops", "police", "wanted"), ["WANTED ESCAPE!", "COPS CAN'T CATCH ME"]),
    (("crash", "stunt", "jump", "ramp", "flip", "wreck"), ["INSANE STUNT", "DID THAT JUST HAPPEN?"]),
    (("explode", "explosion", "boom", "shoot", "gun", "chaos"), ["PURE CHAOS", "BOOM! NO WAY"]),
    (("clutch", "win", "perfect", "flawless"), ["CLUTCH MOMENT", "PERFECT RUN"]),
]
DEFAULT_HOOKS = ["WHAT A SHOT", "NO WAY!", "5-STAR ESCAPE!"]

KEYWORD_TAGS: list[tuple[tuple[str, ...], str]] = [
    (("gta 6", "gta6"), "#GTA6"),
    (("vice city",), "#ViceCity"),
    (("online",), "#GTAOnline"),
    (("police", "cops", "wanted", "chase"), "#GTAPolice"),
    (("stunt", "jump", "ramp", "flip"), "#GTAStunts"),
    (("car", "driving", "crash", "wreck"), "#GTACars"),
]

TITLE_TEMPLATES = ["You Won't Believe This {t}", "Wait For It: {t}", "{t} Goes Totally Wrong"]


@dataclass
class ShortMetadata:
    thumb_hook: str
    yt_title: str
    yt_description: str
    ig_caption: str
    hashtags: list[str]


# ---------------------------------------------------------------------------
# Frame extraction
# ---------------------------------------------------------------------------

def extract_peak_frame(video_path: Path, peak_sec: float, out_path: Path) -> None:
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", f"{max(peak_sec, 0.0):.3f}",
        "-i", str(video_path),
        "-vframes", "1",
        "-q:v", "2",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg produced no frame at {peak_sec}s")


# ---------------------------------------------------------------------------
# LLM metadata
# ---------------------------------------------------------------------------

def _image_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _call_gemini(api_key: str, frame: Path, user_text: str) -> str:
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{
            "role": "user",
            "parts": [
                {"text": user_text},
                {"inline_data": {"mime_type": "image/jpeg", "data": _image_b64(frame)}},
            ],
        }],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9},
    }
    resp = requests.post(url, headers={"x-goog-api-key": api_key}, json=body, timeout=60)
    resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


def _call_openai(api_key: str, frame: Path, user_text: str) -> str:
    body = {
        "model": "gpt-4o-mini",
        "temperature": 0.9,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{_image_b64(frame)}"}},
            ]},
        ],
    }
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json=body,
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def _parse_json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("LLM response contained no JSON object")
    return json.loads(cleaned[start:end + 1])


def _validate_llm_payload(payload: dict[str, Any]) -> dict[str, Any]:
    missing = [key for key in REQUIRED_LLM_KEYS if key not in payload]
    if missing:
        raise ValueError(f"LLM payload missing keys: {missing}")
    if not isinstance(payload["hashtags"], list):
        raise ValueError("LLM hashtags must be a list")
    return payload


def generate_with_llm(frame: Path, transcript: str, theme_prompt: str) -> Optional[dict[str, Any]]:
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not gemini_key and not openai_key:
        log.info("No LLM API key configured; using rule-based metadata")
        return None

    user_text = USER_PROMPT_TEMPLATE.format(
        transcript=transcript.strip() or "(none)",
        theme=theme_prompt.strip() or "(none)",
    )
    try:
        if gemini_key:
            raw_text = _call_gemini(gemini_key, frame, user_text)
        else:
            raw_text = _call_openai(openai_key, frame, user_text)
        return _validate_llm_payload(_parse_json_object(raw_text))
    except Exception:
        log.exception("LLM metadata generation failed; using rule-based metadata")
        return None


# ---------------------------------------------------------------------------
# Rule-based fallback (offline)
# ---------------------------------------------------------------------------

def _fit_title(base: str) -> str:
    base = re.sub(r"\s*#shorts\s*$", "", base, flags=re.IGNORECASE).strip()
    room = TITLE_MAX_CHARS - len(SHORTS_SUFFIX)
    if len(base) > room:
        base = base[:room].rsplit(" ", 1)[0].rstrip(" ,.-:") or base[:room]
    return base + SHORTS_SUFFIX


def _build_fallback(transcript: str, theme_prompt: str) -> dict[str, Any]:
    source = f"{theme_prompt} {transcript}".strip()
    lowered = source.lower()
    seed = len(source)

    hook_options = next(
        (options for words, options in KEYWORD_HOOKS if any(w in lowered for w in words)),
        DEFAULT_HOOKS,
    )
    hook = hook_options[seed % len(hook_options)]

    topic_source = theme_prompt.strip() or transcript.strip() or "GTA gameplay"
    topic = " ".join(topic_source.split()[:7]).strip(" .,!?")
    title = _fit_title(TITLE_TEMPLATES[seed % len(TITLE_TEMPLATES)].format(t=topic))

    description = (
        f"{topic[:1].upper() + topic[1:]} in GTA, caught on camera. "
        "Watch to the end for the full moment and tell us what you would have done differently."
    )
    lead = hook.capitalize()
    lead = lead if lead[-1] in "!?." else f"{lead}."
    caption = f"{lead} Would you have pulled that off? Tell us in the comments!"

    tags: list[str] = []
    for words, tag in KEYWORD_TAGS:
        if any(w in lowered for w in words) and tag not in tags:
            tags.append(tag)

    return {
        "thumb_hook": hook,
        "yt_title": title,
        "yt_description": description,
        "ig_caption": caption,
        "hashtags": tags,
    }


# ---------------------------------------------------------------------------
# Sanitising
# ---------------------------------------------------------------------------

def _clean_hook(raw: str) -> str:
    text = re.sub(r"[^A-Za-z0-9!?'\- ]", " ", str(raw)).upper()
    words = text.split()[:HOOK_MAX_WORDS]
    return " ".join(words) or "WHAT A SHOT"


def _clean_hashtags(raw: list[Any]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        body = re.sub(r"[^A-Za-z0-9_]", "", str(item).lstrip("#"))
        if not body:
            continue
        tag = f"#{body}"
        if tag.lower() in seen:
            continue
        seen.add(tag.lower())
        out.append(tag)
        if len(out) == HASHTAG_COUNT:
            break
    for tag in BASE_HASHTAGS:
        if len(out) == HASHTAG_COUNT:
            break
        if tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return out


def _sanitize(raw: dict[str, Any]) -> ShortMetadata:
    return ShortMetadata(
        thumb_hook=_clean_hook(raw.get("thumb_hook", "")),
        yt_title=_fit_title(str(raw.get("yt_title", "")).strip() or "GTA Moment"),
        yt_description=str(raw.get("yt_description", "")).strip(),
        ig_caption=str(raw.get("ig_caption", "")).strip(),
        hashtags=_clean_hashtags(raw.get("hashtags") or []),
    )


# ---------------------------------------------------------------------------
# Thumbnail styling
# ---------------------------------------------------------------------------

def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return ImageFont.truetype(candidate, size)
    log.warning("Hook font not found; using Pillow default font")
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _crop_to_vertical(img: Image.Image) -> Image.Image:
    target = THUMB_W / THUMB_H
    w, h = img.size
    if w / h > target:
        new_w = round(h * target)
        left = (w - new_w) // 2
        img = img.crop((left, 0, left + new_w, h))
    else:
        new_h = round(w / target)
        top = (h - new_h) // 2
        img = img.crop((0, top, w, top + new_h))
    return img.resize((THUMB_W, THUMB_H), Image.LANCZOS)


def _ramp(v: int) -> int:
    return min(255, max(0, (v - 110) * 3))


def _add_vignette(img: Image.Image) -> Image.Image:
    gradient = Image.linear_gradient("L").resize((THUMB_W, THUMB_H))  # 0 top -> 255 bottom
    top = ImageOps.invert(gradient).point(_ramp)
    bottom = gradient.point(_ramp)
    mask = ImageChops.lighter(top, bottom).point(lambda v: int(v * 0.8))
    shade = Image.new("RGB", img.size, (0, 0, 0))
    return Image.composite(shade, img, mask)


def _measure(draw: ImageDraw.ImageDraw, text: str, font: Any, stroke: int) -> tuple[int, int]:
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    return right - left, bottom - top


def _wrap_words(draw: ImageDraw.ImageDraw, words: list[str], font: Any, stroke: int, max_w: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or _measure(draw, candidate, font, stroke)[0] <= max_w:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _layout_hook(draw: ImageDraw.ImageDraw, hook: str) -> tuple[Any, int, list[str]]:
    words = hook.split()
    max_w = int(THUMB_W * 0.84)
    for size in range(200, 60, -8):
        font = _load_font(size)
        stroke = max(6, size // 11)
        lines = _wrap_words(draw, words, font, stroke, max_w)
        if len(lines) <= HOOK_MAX_LINES and all(
            _measure(draw, line, font, stroke)[0] <= max_w for line in lines
        ):
            return font, stroke, lines
    return _load_font(60), 6, [hook]


def _draw_hook(img: Image.Image, hook: str) -> None:
    draw = ImageDraw.Draw(img)
    font, stroke, lines = _layout_hook(draw, hook)
    heights = [_measure(draw, line, font, stroke)[1] for line in lines]
    total = sum(heights) + HOOK_LINE_GAP * (len(lines) - 1)
    y = int(THUMB_H * HOOK_CENTER_Y_RATIO - total / 2)
    for line, height in zip(lines, heights):
        draw.text(
            (THUMB_W / 2, y),
            line,
            font=font,
            fill=HOOK_FILL,
            stroke_width=stroke,
            stroke_fill=HOOK_STROKE,
            anchor="mt",
        )
        y += height + HOOK_LINE_GAP


def style_thumbnail(frame: Path, hook: str, out_path: Path) -> None:
    img = Image.open(frame).convert("RGB")
    img = _crop_to_vertical(img)
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.18)
    img = _add_vignette(img)
    _draw_hook(img, hook)
    img.save(out_path, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

def _r2_client():
    account_id = os.environ["R2_ACCOUNT_ID"]
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
    )


def upload_thumbnail(local_path: Path, key: str) -> str:
    _r2_client().upload_file(
        str(local_path),
        os.environ["R2_BUCKET"],
        key,
        ExtraArgs={"ContentType": "image/jpeg", "CacheControl": "public, max-age=31536000"},
    )
    return f"{os.environ['R2_PUBLIC_BASE_URL'].rstrip('/')}/{key}"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def generate_metadata_bundle(
    *,
    job_id: str,
    video_path: Path,
    peak_sec: float,
    transcript: str,
    theme_prompt: str,
) -> dict[str, Any]:
    transcript = transcript or ""
    theme_prompt = theme_prompt or ""
    fallback = _build_fallback(transcript, theme_prompt)

    with tempfile.TemporaryDirectory(prefix=f"meta-{job_id}-") as tmp_name:
        tmp = Path(tmp_name)
        frame = tmp / "peak.jpg"
        thumb = tmp / "thumbnail.jpg"

        have_frame = False
        try:
            extract_peak_frame(video_path, peak_sec, frame)
            have_frame = True
        except Exception:
            log.exception("Peak frame extraction failed for job %s", job_id)

        llm = generate_with_llm(frame, transcript, theme_prompt) if have_frame else None
        merged = {**fallback, **{k: v for k, v in (llm or {}).items() if v}}
        meta = _sanitize(merged)

        thumbnail_url: Optional[str] = None
        if have_frame:
            try:
                style_thumbnail(frame, meta.thumb_hook, thumb)
                thumbnail_url = upload_thumbnail(thumb, f"jobs/{job_id}/thumbnail.jpg")
            except Exception:
                log.exception("Thumbnail generation or upload failed for job %s", job_id)

    return {
        "thumbnail_url": thumbnail_url,
        "yt_title": meta.yt_title,
        "yt_description": meta.yt_description,
        "ig_caption": meta.ig_caption,
        "hashtags": meta.hashtags,
    }
