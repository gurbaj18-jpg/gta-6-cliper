"""API server for GTA Clipper: job status, user history, and post-render finalisation."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from supabase import Client, create_client

from metadata_generator import generate_metadata_bundle

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

JOB_COLUMNS = (
    "id,status,video_url,thumbnail_url,yt_title,yt_description,"
    "ig_caption,hashtags,created_at,updated_at"
)

app = FastAPI(title="GTA Clipper API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _supabase() -> Client:
    return create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])


@app.get("/api/status/{job_id}")
def get_status(job_id: str) -> dict:
    rows = (
        _supabase().table("video_jobs").select(JOB_COLUMNS).eq("id", job_id).limit(1).execute().data
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Job not found")
    return rows[0]


@app.get("/api/my-videos")
def my_videos(authorization: str = Header(...)) -> list[dict]:
    sb = _supabase()
    token = authorization.removeprefix("Bearer ").strip()
    try:
        user = sb.auth.get_user(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    if not user or not user.user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return (
        sb.table("video_jobs")
        .select(JOB_COLUMNS)
        .eq("user_id", user.user.id)
        .order("created_at", desc=True)
        .execute()
        .data
        or []
    )


def finalize_rendered_short(job_id: str, video_path: str, peak_sec: float) -> None:
    """Call this from the render worker right after the final vertical Short is written."""
    sb = _supabase()
    rows = (
        sb.table("video_jobs").select("transcript,theme_prompt").eq("id", job_id).limit(1).execute().data
    )
    row = rows[0] if rows else {}
    bundle = generate_metadata_bundle(
        job_id=job_id,
        video_path=Path(video_path),
        peak_sec=peak_sec,
        transcript=row.get("transcript") or "",
        theme_prompt=row.get("theme_prompt") or "",
    )
    sb.table("video_jobs").update(
        {**bundle, "updated_at": datetime.now(timezone.utc).isoformat()}
    ).eq("id", job_id).execute()
    log.info("Metadata saved for job %s", job_id)
