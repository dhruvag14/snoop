from __future__ import annotations

import math
import time

import cv2
import numpy as np

from detector.scene_profile import get_scene_profile


# Memory registries
threat_memory = {}       # track_id -> float (current score)
loiter_start_times = {}  # track_id -> timestamp
last_seen = {}           # track_id -> timestamp
trajectory_history = {}  # track_id -> list of (x, y) coordinates
zone_entry_times = {}    # track_id -> {zone_name: timestamp}


def _polygon_contains(point, coordinates):
    if not coordinates or len(coordinates) < 3:
        return False

    polygon = np.array(coordinates, dtype=np.int32).reshape((-1, 1, 2))
    return cv2.pointPolygonTest(polygon, (float(point[0]), float(point[1])), False) >= 0


def _update_history(track_id, point, maxlen):
    history = trajectory_history.setdefault(track_id, [])
    history.append((float(point[0]), float(point[1])))
    if len(history) > maxlen:
        history.pop(0)
    return history


def _motion_ratio(history, frame_shape=None):
    if len(history) < 2:
        return 1.0

    distances = []
    for (x1, y1), (x2, y2) in zip(history[:-1], history[1:]):
        distances.append(math.hypot(x2 - x1, y2 - y1))

    if not distances:
        return 1.0

    avg_motion = sum(distances) / len(distances)
    if frame_shape and len(frame_shape) >= 2:
        frame_scale = float(max(frame_shape[0], frame_shape[1]))
    else:
        frame_scale = 1000.0

    return avg_motion / frame_scale


def _pick_zone(bbox, zones):
    if not bbox or len(bbox) < 4:
        return None

    bottom_center = ((bbox[0] + bbox[2]) / 2.0, bbox[3])
    for zone in zones:
        if _polygon_contains(bottom_center, zone.get("coordinates", [])):
            return zone
    return None


def calculate_threat_score(track_id, bbox=None, detection_confidence=1.0, active_count=0, frame_shape=None):
    """Scene-aware threat scoring that uses the saved CCTV profile and zone geometry."""
    profile = get_scene_profile()
    zones = profile.get("zones", [])
    current_time = time.time()

    last_seen[track_id] = current_time
    if track_id not in loiter_start_times:
        loiter_start_times[track_id] = current_time
        threat_memory[track_id] = 10.0

    loiter_duration = current_time - loiter_start_times[track_id]
    score = 10.0 + min(20.0, loiter_duration * 1.6)
    activity = "NORMAL"

    current_point = None
    history = []
    if bbox is not None and len(bbox) >= 4:
        bbox_width = bbox[2] - bbox[0]
        bbox_height = bbox[3] - bbox[1]
        # Aspect ratio > 1.5 implies width is significantly greater than height (person is horizontal)
        is_fallen = bbox_width > (bbox_height * 1.5)

        current_point = ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)
        history = _update_history(track_id, current_point, maxlen=30)
        motion_ratio = _motion_ratio(history, frame_shape)
        
        slow_motion = motion_ratio <= float(profile.get("slow_motion_ratio", 0.008))
        fast_motion = motion_ratio >= float(profile.get("fast_motion_ratio", 0.06))
        is_running = motion_ratio >= 0.09  # Significantly higher velocity threshold

        # Erratic movement: trajectory is much longer than the net straight-line displacement
        is_erratic = False
        if len(history) >= 15:
            total_dist = sum(math.hypot(history[i][0]-history[i-1][0], history[i][1]-history[i-1][1]) for i in range(1, len(history)))
            net_dist = math.hypot(history[-1][0]-history[0][0], history[-1][1]-history[0][1])
            if total_dist > max(5.0, net_dist * 2.5) and motion_ratio > 0.01:
                is_erratic = True

        matched_zone = _pick_zone(bbox, zones)
        zone_state = zone_entry_times.setdefault(track_id, {})

        is_restricted_zone = False
        if matched_zone is not None:
            zone_name = matched_zone.get("name", "zone")
            threshold = max(1.0, float(matched_zone.get("loitering_threshold_seconds", 5.0)))
            zone_state.setdefault(zone_name, current_time)
            zone_dwell = current_time - zone_state[zone_name]
            zone_pressure = min(30.0, (zone_dwell / threshold) * 20.0)

            score += zone_pressure
            is_restricted_zone = matched_zone.get("is_restricted") or any(token in zone_name.lower() for token in ("restricted", "critical", "secure"))

            if is_restricted_zone:
                score += 30.0
                activity = f"UNAUTHORIZED ACCESS: {zone_name.upper()}"
            elif zone_dwell >= threshold and slow_motion:
                activity = f"LOITERING IN {zone_name.upper()}"
                score += 15.0
            else:
                activity = f"IN {zone_name.upper()}"

            if slow_motion:
                score += 8.0
            elif fast_motion and not is_running:
                score -= 6.0
        else:
            # Clear stale zone entries when the target leaves the zone.
            zone_state.clear()

            if slow_motion and loiter_duration > 8:
                activity = "SUSPICIOUS (POTENTIAL THEFT)"
                score += 10.0
            elif loiter_duration > 15:
                activity = "SUSPICIOUS (POTENTIAL THEFT)"
                score += 8.0

        # Critical Behavior Overrides
        if is_fallen:
            activity = "FALL / ABNORMAL POSTURE"
            score += 40.0
        elif is_running:
            activity = "RUNNING / EVADING"
            score += 25.0
        elif is_erratic:
            activity = "ERRATIC MOVEMENT"
            score += 20.0

        crowd_threshold = int(profile.get("crowd_threshold", 5))
        if active_count >= crowd_threshold:
            activity = "CROWDING"
            score += min(15.0, (active_count - crowd_threshold + 1) * 3.0)

        conf = float(detection_confidence) if detection_confidence is not None else 1.0
        if conf < 0.45:
            score -= 6.0
        elif conf > 0.75:
            score += 2.0

    score = max(0.0, min(100.0, score))
    threat_memory[track_id] = score

    HIGH_RISK_ACTIVITIES = ("CROWDING", "FALL / ABNORMAL POSTURE", "RUNNING / EVADING", "ERRATIC MOVEMENT", "SUSPICIOUS (POTENTIAL THEFT)")

    if score >= 70.0 or "LOITERING" in activity or "UNAUTHORIZED ACCESS" in activity or activity in HIGH_RISK_ACTIVITIES:
        level = "HIGH"
        color = (0, 0, 255)
    elif score >= 45.0:
        level = "MEDIUM"
        color = (0, 255, 255)
    else:
        level = "LOW"
        color = (0, 255, 0)

    return int(score), level, color, activity, history


def cleanup_old_tracks():
    profile = get_scene_profile()
    retention = float(profile.get("track_retention_seconds", 8.0))
    current_time = time.time()
    remove_ids = []

    for track_id, seen_time in list(last_seen.items()):
        if current_time - seen_time > retention:
            remove_ids.append(track_id)

    for track_id in remove_ids:
        last_seen.pop(track_id, None)
        threat_memory.pop(track_id, None)
        loiter_start_times.pop(track_id, None)
        trajectory_history.pop(track_id, None)
        zone_entry_times.pop(track_id, None)