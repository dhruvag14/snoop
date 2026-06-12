from __future__ import annotations

import copy
import json
from pathlib import Path
from threading import Lock


PROFILE_PATH = Path(__file__).resolve().parents[1] / "zones.json"

DEFAULT_PROFILE = {
    "zones": [],
    "target_fps": 30,
    "confidence_threshold": 0.35,
    "iou_threshold": 0.5,
    "imgsz": 480,
    "max_det": 16,
    "model_name": "yolov8n.pt",
    "tracker": "detector/bytetrack_cctv.yaml",
    "track_buffer": 45,
    "match_thresh": 0.8,
    "new_track_thresh": 0.4,
    "frame_queue_size": 16,
    "clip_pre_seconds": 3,
    "clip_post_seconds": 3,
    "clip_fps": 15,
    "crowd_threshold": 5,
    "slow_motion_ratio": 0.008,
    "fast_motion_ratio": 0.06,
    "track_retention_seconds": 8,
}


_cache_lock = Lock()
_cached_profile = None
_cached_mtime = None


def _normalize_zone(zone: dict) -> dict:
    coords = zone.get("coordinates") or []
    normalized_points = []
    for point in coords:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        normalized_points.append([int(point[0]), int(point[1])])

    return {
        "name": str(zone.get("name", "zone")),
        "coordinates": normalized_points,
        "loitering_threshold_seconds": float(zone.get("loitering_threshold_seconds", 5.0)),
        "is_restricted": bool(zone.get("is_restricted", False)),
    }


def _load_profile_from_disk() -> dict:
    profile = copy.deepcopy(DEFAULT_PROFILE)

    if not PROFILE_PATH.exists():
        return profile

    try:
        with open(PROFILE_PATH, "r", encoding="utf-8") as handle:
            raw_profile = json.load(handle) or {}
    except Exception:
        return profile

    if isinstance(raw_profile, dict):
        profile.update({k: v for k, v in raw_profile.items() if k != "zones"})
        profile["zones"] = [_normalize_zone(zone) for zone in raw_profile.get("zones", []) if isinstance(zone, dict)]

    return profile


def get_scene_profile(force_reload: bool = False) -> dict:
    global _cached_profile, _cached_mtime

    try:
        mtime = PROFILE_PATH.stat().st_mtime
    except FileNotFoundError:
        mtime = None

    with _cache_lock:
        if force_reload or _cached_profile is None or mtime != _cached_mtime:
            _cached_profile = _load_profile_from_disk()
            _cached_mtime = mtime
        return copy.deepcopy(_cached_profile)


def save_scene_profile(profile: dict) -> dict:
    merged_profile = copy.deepcopy(DEFAULT_PROFILE)
    if isinstance(profile, dict):
        merged_profile.update({k: v for k, v in profile.items() if k != "zones"})
        merged_profile["zones"] = [_normalize_zone(zone) for zone in profile.get("zones", []) if isinstance(zone, dict)]

    PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(PROFILE_PATH, "w", encoding="utf-8") as handle:
        json.dump(merged_profile, handle, indent=2)

    with _cache_lock:
        global _cached_profile, _cached_mtime
        _cached_profile = copy.deepcopy(merged_profile)
        try:
            _cached_mtime = PROFILE_PATH.stat().st_mtime
        except FileNotFoundError:
            _cached_mtime = None

    return copy.deepcopy(merged_profile)