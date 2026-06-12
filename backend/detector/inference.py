import time
from pathlib import Path

from ultralytics import YOLO
import cv2
import numpy as np
from detector.threat_analysis import (
    calculate_threat_score,
    cleanup_old_tracks,
)
from detector.scene_profile import get_scene_profile
import threat_state

# Model will be initialized via `initialize_model` on app startup
model = None
last_frame_time = 0.0


def _resolve_tracker_path(profile):
    tracker_value = profile.get("tracker", "bytetrack_cctv.yaml")
    if tracker_value.startswith("detector/"):
        tracker_value = tracker_value.replace("detector/", "", 1)
    elif tracker_value.startswith("backend/detector/"):
        tracker_value = tracker_value.replace("backend/detector/", "", 1)
        
    tracker_path = Path(tracker_value)
    if not tracker_path.is_absolute():
        tracker_path = Path(__file__).resolve().parent / tracker_value
    return str(tracker_path)


def initialize_model(path=None):
    global model
    if model is None:
        if path is None:
            path = get_scene_profile().get("model_name", "yolov8n.pt")
        model = YOLO(path)
    return model

def process_frame(frame):
    global last_frame_time
    profile = get_scene_profile()
    cleanup_old_tracks()
    
    current_time = time.time()
    fps = 1.0 / (current_time - last_frame_time) if last_frame_time > 0 else 0.0
    last_frame_time = current_time

    # Removed Smart Initial Safeguard for debugging

    if model is None:
        raise RuntimeError("Model not initialized. Call initialize_model() before processing frames.")

    tracker_path = _resolve_tracker_path(profile)
    detection_conf = float(profile.get("confidence_threshold", 0.35))
    detection_iou = float(profile.get("iou_threshold", 0.5))
    imgsz = int(profile.get("imgsz", 960))
    max_det = int(profile.get("max_det", 24))

    results = model.track(
        source=frame,
        persist=True,
        verbose=False,
        tracker=tracker_path,
        conf=detection_conf,
        iou=detection_iou,
        imgsz=imgsz,
        max_det=max_det,
        classes=[0]
    )

    annotated_frame = frame.copy()

    # Draw saved camera zones so the live feed matches the configured CCTV layout.
    for zone in profile.get("zones", []):
        coordinates = zone.get("coordinates", [])
        if len(coordinates) < 3:
            continue
        polygon = np.array(coordinates, dtype=np.int32).reshape((-1, 1, 2))
        is_restricted = bool(zone.get("is_restricted", False)) or any(
            token in zone.get("name", "").lower() for token in ("restricted", "critical", "secure")
        )
        color = (0, 0, 255) if is_restricted else (255, 180, 0)
        cv2.polylines(annotated_frame, [polygon], isClosed=True, color=color, thickness=2)
        label_point = tuple(polygon[0][0])
        cv2.putText(
            annotated_frame,
            zone.get("name", "zone"),
            (int(label_point[0]), int(label_point[1]) - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            color,
            2,
        )

    threat_state.live_threats.clear()

    if (
        results
        and results[0].boxes is not None
        and results[0].boxes.id is not None
    ):
        boxes = results[0].boxes.xyxy.cpu().numpy()
        ids = results[0].boxes.id.cpu().numpy()
        confs = results[0].boxes.conf.cpu().numpy() if results[0].boxes.conf is not None else None
        active_count = len(boxes)

        for index, (box, track_id) in enumerate(zip(boxes, ids)):
            x1, y1, x2, y2 = map(int, box)
            conf = float(confs[index]) if confs is not None and index < len(confs) else 1.0

            if conf < detection_conf:
                continue

            # Safeguard conversion to standard primitive values
            bbox_list = [float(x1), float(y1), float(x2), float(y2)]

            score, level, color, activity, history = (
                calculate_threat_score(
                    track_id,
                    bbox_list,
                    detection_confidence=conf,
                    active_count=active_count,
                    frame_shape=frame.shape,
                )
            )

            threat_state.live_threats.append({
                "id": int(track_id),
                "score": int(score),
                "level": level,
                "activity": activity,
                "event": f"{activity} DETECTED"
            })

            if history and len(history) > 1:
                for i in range(1, len(history)):
                    pt1 = (int(history[i-1][0]), int(history[i-1][1]))
                    pt2 = (int(history[i][0]), int(history[i][1]))
                    thickness = int(np.interp(i, [0, len(history)], [1, 3]))
                    cv2.line(annotated_frame, pt1, pt2, color, thickness)

            # Draw the tracking bounding box around the person
            cv2.rectangle(
                annotated_frame,
                (x1, y1),
                (x2, y2),
                color,
                2
            )

            label = (
                f"ID {int(track_id)} "
                f"| {score}% {level} "
                f"| {activity}"
            )

            cv2.putText(
                annotated_frame,
                label,
                (x1, y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                color,
                2
            )

    persons = len(threat_state.live_threats)
    alert = None

    if persons >= int(profile.get("crowd_threshold", 5)):
        alert = "Crowd Detected"
        cv2.rectangle(annotated_frame, (0, 0), (annotated_frame.shape[1], 40), (0, 0, 255), -1)
        cv2.putText(annotated_frame, "WARNING: CROWD DENSITY ALERT", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)

    hud_text = f"FPS: {fps:.1f} | Persons: {persons} | High Threats: {len([t for t in threat_state.live_threats if t['level'] == 'HIGH'])}"
    cv2.putText(annotated_frame, hud_text, (10, annotated_frame.shape[0] - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)

    return annotated_frame, persons, alert