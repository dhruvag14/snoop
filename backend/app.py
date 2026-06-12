from fastapi import FastAPI, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware

import cv2
import numpy as np
import time
import threading

from detector.inference import process_frame, initialize_model
from detector.scene_profile import get_scene_profile, save_scene_profile, DEFAULT_PROFILE
import asyncio

import shared_frame
import threat_state
from db import init_db, save_event
from db import list_events
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import json
import os
from db import clear_snapshot_reference, clear_events

# Zones config path
ZONES_PATH = Path(__file__).resolve().parent / 'zones.json'

# Cooldown tracking: track_id -> last saved timestamp (prevents duplicate DB writes every frame)
_event_last_saved = {}
EVENT_COOLDOWN_SECONDS = 30  # minimum seconds between saving the same track_id's incident


def ensure_zones_file():
    if not ZONES_PATH.exists():
        default = {"zones": [], "target_fps": 30}
        with open(ZONES_PATH, 'w') as f:
            json.dump(default, f, indent=2)


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup_event():
    profile = get_scene_profile(force_reload=True)
    # Initialize model once and DB
    try:
        initialize_model(profile.get("model_name", "yolov8n.pt"))
    except Exception as e:
        print("Model initialization warning:", e)
    init_db()

    # Ensure snapshots directory exists and mount it
    snapshots_dir = Path(__file__).resolve().parent / "snapshots"
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/snapshots", StaticFiles(directory=str(snapshots_dir)), name="snapshots")
    ensure_zones_file()
    app.mount("/zones", StaticFiles(directory=str(Path(__file__).resolve().parent)), name="zones")

    # Privacy settings
    global PRIVACY_BLUR, face_cascade
    PRIVACY_BLUR = True
    try:
        face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        if face_cascade.empty():
            face_cascade = None
    except Exception:
        face_cascade = None

    # Snapshot retention settings (seconds)
    global SNAPSHOT_RETENTION_SECONDS, SNAPSHOT_CLEANUP_INTERVAL
    SNAPSHOT_RETENTION_SECONDS = int(os.environ.get('SNAPSHOT_RETENTION_SECONDS', 60 * 60 * 24))
    SNAPSHOT_CLEANUP_INTERVAL = int(os.environ.get('SNAPSHOT_CLEANUP_INTERVAL', 60 * 30))

    # Clip extraction settings
    global CLIP_PRE_SECONDS, CLIP_POST_SECONDS, CLIP_FPS
    CLIP_PRE_SECONDS = int(os.environ.get('CLIP_PRE_SECONDS', profile.get('clip_pre_seconds', 3)))
    CLIP_POST_SECONDS = int(os.environ.get('CLIP_POST_SECONDS', profile.get('clip_post_seconds', 3)))
    CLIP_FPS = int(os.environ.get('CLIP_FPS', profile.get('clip_fps', 15)))

    # MUST set queue capacity BEFORE starting worker — set_queue_capacity() replaces the
    # Queue object entirely, so if the worker starts first it blocks on the old Queue
    # and never sees frames that arrive on the new one.
    try:
        from shared_frame import set_buffer_capacity, set_queue_capacity
        capacity = int((CLIP_PRE_SECONDS + CLIP_POST_SECONDS) * CLIP_FPS * 1.5)
        set_buffer_capacity(capacity)
        set_queue_capacity(int(profile.get('frame_queue_size', 4)))
        print(f"[startup] Queue capacity set to {profile.get('frame_queue_size', 4)}")
    except Exception as e:
        print(f"[startup] Queue setup warning: {e}")

    # Start background worker thread AFTER queue is configured
    t = threading.Thread(target=background_worker, daemon=True)
    t.start()
    print("[startup] Background worker thread started")

    # Start snapshot cleanup thread
    t2 = threading.Thread(target=snapshot_cleanup_worker, daemon=True)
    t2.start()



@app.post("/upload_frame")
async def upload_frame(file: UploadFile = File(...)):
    contents = await file.read()
    if len(contents) == 0:
        print("[DEBUG] Received 0-byte frame from frontend!")
        return {"status": "error", "message": "empty frame"}
    
    # Just in case it's literally 'null'
    if contents == b'null':
        print("[DEBUG] Received 'null' string from frontend!")
        return {"status": "error", "message": "null frame"}

    ok = shared_frame.enqueue_frame(contents)
    return {"status": "ok", "enqueued": ok, "size": len(contents)}


def background_worker():
    """Consume frames from `shared_frame.frame_queue`, run inference and store latest annotated JPEG."""
    snapshots_dir = Path(__file__).resolve().parent / "snapshots"
    print("[worker] Started — running warmup inference in worker thread...")
    try:
        dummy = np.zeros((240, 320, 3), dtype=np.uint8)
        from detector.inference import model as _warmup_model, initialize_model as _init
        m = _warmup_model or _init()
        if m is not None:
            m.predict(dummy, verbose=False, imgsz=320)
        print("[worker] Warmup complete — ready to process real frames!")
    except Exception as e:
        print(f"[worker] Warmup failed (non-fatal): {e}")

    print("[worker] Entering main loop, waiting for frames...")
    while True:
        try:
            # Block until at least one frame arrives
            frame_bytes = shared_frame.frame_queue.get()

            # Drain any additional queued frames — only process the LATEST one.
            # This prevents stale frames from accumulating during slow CPU inference.
            drained = 0
            while not shared_frame.frame_queue.empty():
                try:
                    frame_bytes = shared_frame.frame_queue.get_nowait()
                    drained += 1
                except Exception:
                    break
            if drained:
                print(f"[worker] Drained {drained} stale frames, processing latest")

            if not frame_bytes or len(frame_bytes) == 0 or frame_bytes == b'null':
                continue

            npimg = np.frombuffer(frame_bytes, np.uint8)
            frame = cv2.imdecode(npimg, cv2.IMREAD_COLOR)

            if frame is None:
                print("[worker] imdecode failed — skipping frame")
                continue

            print(f"[worker] Running inference on frame {frame.shape}...")
            t0 = time.time()
            annotated_frame, persons, alert = process_frame(frame)
            print(f"[worker] Inference done in {time.time()-t0:.2f}s — persons={persons}")

            if annotated_frame is None:
                print("[worker] process_frame returned None")
                continue

            shared_frame.add_raw_frame(time.time(), annotated_frame)

            success, buffer = cv2.imencode('.jpg', annotated_frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not success:
                print("[worker] cv2.imencode failed")
                continue

            frame_bytes_out = buffer.tobytes()

            with shared_frame.latest_lock:
                shared_frame.latest_annotated = frame_bytes_out
                print(f"[worker] latest_annotated updated ({len(frame_bytes_out)} bytes)")


            # Persist events: only save HIGH-level threats, with cooldown to prevent duplicate rows
            for t in threat_state.live_threats:
                try:
                    level = t.get('level')
                    track_id = t.get('id')
                    ts = time.time()

                    # Skip non-HIGH incidents — only log serious threats
                    if level != 'HIGH':
                        continue

                    # Cooldown: skip if we already saved this track_id recently
                    last_saved = _event_last_saved.get(track_id, 0)
                    if ts - last_saved < EVENT_COOLDOWN_SECONDS:
                        continue

                    _event_last_saved[track_id] = ts
                    snapshot_path = None
                    # Save a snapshot file for HIGH-level incidents
                    if level == 'HIGH':
                        filename = f"{int(ts)}_{t.get('id')}.jpg"
                        snapshot_path = f"/snapshots/{filename}"
                        snap_file = snapshots_dir / filename
                        # Write snapshot, apply privacy blur if enabled
                        try:
                            snapshot_img = annotated_frame.copy()
                            if PRIVACY_BLUR and face_cascade is not None:
                                gray = cv2.cvtColor(snapshot_img, cv2.COLOR_BGR2GRAY)
                                faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
                                for (x, y, w, h) in faces:
                                    roi = snapshot_img[y:y+h, x:x+w]
                                    if roi.size == 0:
                                        continue
                                    blurred = cv2.GaussianBlur(roi, (51, 51), 0)
                                    snapshot_img[y:y+h, x:x+w] = blurred
                            r2, b2 = cv2.imencode('.jpg', snapshot_img, [cv2.IMWRITE_JPEG_QUALITY, 80])
                            if r2:
                                with open(snap_file, 'wb') as f:
                                    f.write(b2.tobytes())
                            else:
                                with open(snap_file, 'wb') as f:
                                    f.write(frame_bytes_out)
                        except Exception:
                            with open(snap_file, 'wb') as f:
                                f.write(frame_bytes_out)

                    # save event and get id so we can update clip path later
                    try:
                        event_id = save_event(ts, t.get('id'), t.get('score'), level, t.get('activity'), t.get('event'), snapshot_path)
                    except Exception:
                        event_id = None

                    # spawn clip writer thread to collect frames and write a short MP4 clip
                    if event_id is not None:
                        try:
                            from db import update_event_clip
                            def clip_worker(eid, trigger_ts, pre, post, outname, fps):
                                # wait until post seconds have likely been collected
                                wait = post
                                time.sleep(wait)
                                try:
                                    from shared_frame import get_frames_in_range
                                    frames = get_frames_in_range(trigger_ts - pre, trigger_ts + post)
                                    if len(frames) == 0:
                                        return
                                    out_path = snapshots_dir / outname
                                    h, w = frames[0].shape[:2]
                                    fourcc = cv2.VideoWriter_fourcc(*'avc1')
                                    writer = cv2.VideoWriter(str(out_path), fourcc, float(fps), (w, h))
                                    for fr in frames:
                                        try:
                                            writer.write(fr)
                                        except Exception:
                                            pass
                                    writer.release()
                                    try:
                                        update_event_clip(eid, f"/snapshots/{outname}")
                                    except Exception:
                                        pass
                                except Exception:
                                    return

                            clip_name = f"{int(ts)}_{t.get('id')}.mp4"
                            th = threading.Thread(target=clip_worker, args=(event_id, ts, CLIP_PRE_SECONDS, CLIP_POST_SECONDS, clip_name, CLIP_FPS), daemon=True)
                            th.start()
                        except Exception:
                            pass
                except Exception as e:
                    print('Error saving event:', e)

        except Exception as e:
            print("Background worker error:", e)
            time.sleep(0.1)


def generate_frames():

    while True:

        try:
            with shared_frame.latest_lock:
                data = shared_frame.latest_annotated

            if data is None:
                time.sleep(0.03)
                continue

            yield (
                b'--frame\r\n'
                b'Content-Type: image/jpeg\r\n\r\n'
                + data +
                b'\r\n'
            )

            time.sleep(0.03)

        except Exception as e:
            print("VIDEO STREAM ERROR:", e)
            time.sleep(0.1)
            continue


def snapshot_cleanup_worker():
    """Periodically remove old snapshot files and clear DB references."""
    snapshots_dir = Path(__file__).resolve().parent / "snapshots"
    while True:
        try:
            now = time.time()
            if not snapshots_dir.exists():
                time.sleep(SNAPSHOT_CLEANUP_INTERVAL)
                continue

            for f in snapshots_dir.iterdir():
                if not f.is_file():
                    continue
                try:
                    mtime = f.stat().st_mtime
                except Exception:
                    continue
                age = now - mtime
                if age <= SNAPSHOT_RETENTION_SECONDS:
                    continue
                name = f.name
                try:
                    f.unlink()
                except Exception:
                    # couldn't delete, skip
                    continue
                try:
                    clear_snapshot_reference(name)
                except Exception:
                    pass

            time.sleep(SNAPSHOT_CLEANUP_INTERVAL)
        except Exception as e:
            print('Snapshot cleanup error:', e)
            time.sleep(SNAPSHOT_CLEANUP_INTERVAL)


def run_snapshot_cleanup_once():
    """Run a single pass of snapshot cleanup and return number of files deleted."""
    snapshots_dir = Path(__file__).resolve().parent / "snapshots"
    removed = 0
    if not snapshots_dir.exists():
        return removed

    now = time.time()
    for f in snapshots_dir.iterdir():
        if not f.is_file():
            continue
        try:
            mtime = f.stat().st_mtime
        except Exception:
            continue
        age = now - mtime
        if age > SNAPSHOT_RETENTION_SECONDS:
            name = f.name
            try:
                f.unlink()
                removed += 1
            except Exception:
                continue
            try:
                clear_snapshot_reference(name)
            except Exception:
                pass
    return removed


@app.post('/admin/cleanup_snapshots')
def admin_cleanup_snapshots():
    """Trigger immediate snapshot cleanup and return count removed."""
    removed = run_snapshot_cleanup_once()
    return {"removed": removed}


@app.post('/admin/delete_snapshot')
def admin_delete_snapshot(payload: dict):
    """Delete a single snapshot file and clear DB references.

    Expects payload {"snapshot_path": "/snapshots/123.jpg"}
    Returns {"deleted": bool, "filename": str}
    """
    sp = payload.get('snapshot_path')
    if not sp:
        return {"error": "snapshot_path required"}

    filename = Path(sp).name
    snapshots_dir = Path(__file__).resolve().parent / "snapshots"
    file_path = snapshots_dir / filename
    removed = False
    try:
        if file_path.exists():
            file_path.unlink()
            removed = True
    except Exception:
        removed = False

    try:
        clear_snapshot_reference(filename)
    except Exception:
        pass

    return {"deleted": removed, "filename": filename}


@app.post('/admin/delete_event')
def admin_delete_event(payload: dict):
    """Delete an event row by id. Expects {"id": 123}. Returns {"deleted": true} or error."""
    eid = payload.get('id')
    if not eid:
        return {"error": "id required"}
    try:
        from db import delete_event
        delete_event(int(eid))
        return {"deleted": True}
    except Exception as e:
        return {"error": str(e)}


@app.post('/admin/clear_events')
def admin_clear_events():
    """Delete all incidents and remove stored snapshots/clips."""
    snapshots_dir = Path(__file__).resolve().parent / "snapshots"
    removed_files = 0
    if snapshots_dir.exists():
        for file_path in snapshots_dir.iterdir():
            if not file_path.is_file():
                continue
            try:
                file_path.unlink()
                removed_files += 1
            except Exception:
                pass

    try:
        clear_events()
    except Exception as e:
        return {"error": str(e)}

    return {"cleared": True, "removed_files": removed_files}


@app.post('/admin/reset_zones')
def admin_reset_zones():
    """Reset saved zones to a default empty profile while keeping camera tuning defaults."""
    reset_profile = dict(DEFAULT_PROFILE)
    reset_profile["zones"] = []
    saved = save_scene_profile(reset_profile)
    ensure_zones_file()
    return {"reset": True, "profile": saved}


@app.get("/video_feed")
def video_feed():

    return StreamingResponse(
        generate_frames(),
        media_type='multipart/x-mixed-replace; boundary=frame'
    )


@app.get("/latest_frame")
def latest_frame():
    """Return the most recent annotated JPEG frame as a plain image/jpeg response."""
    from fastapi import Response as FastAPIResponse
    with shared_frame.latest_lock:
        data = shared_frame.latest_annotated
    if data is None:
        # Return a 1x1 transparent placeholder so the img tag doesn't break
        return FastAPIResponse(status_code=204)
    return FastAPIResponse(content=data, media_type="image/jpeg")


@app.get("/threats")
def get_threats():

    return threat_state.live_threats


@app.get('/events')
def get_events(limit: int = 100):
    try:
        return list_events(limit)
    except Exception as e:
        # avoid 500 when DB schema is in flux; return empty list instead
        print('get_events error:', e)
        return []


@app.get('/zones')
def get_zones():
    ensure_zones_file()
    with open(ZONES_PATH, 'r') as f:
        return json.load(f)


@app.post('/zones')
def post_zones(payload: dict):
    ensure_zones_file()
    current = get_scene_profile(force_reload=True)
    merged = dict(current)
    if isinstance(payload, dict):
        merged.update({k: v for k, v in payload.items() if k != 'zones'})
        if 'zones' in payload:
            merged['zones'] = payload['zones']
    saved = save_scene_profile(merged)
    return {"status": "ok", "profile": saved}


@app.get('/privacy')
def get_privacy():
    try:
        return {"privacy_blur": bool(PRIVACY_BLUR)}
    except NameError:
        return {"privacy_blur": False}


@app.post('/privacy')
def set_privacy(payload: dict):
    global PRIVACY_BLUR
    val = payload.get('privacy_blur')
    PRIVACY_BLUR = bool(val)
    return {"privacy_blur": PRIVACY_BLUR}


@app.websocket("/ws/threats")
async def websocket_threats(ws: WebSocket):
    await ws.accept()
    print('websocket_threats: client accepted')
    try:
        while True:
            # Send snapshot of current threats every second
            print('websocket_threats: sending update, count=', len(threat_state.live_threats))
            await ws.send_json({"threats": threat_state.live_threats})
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return
    except Exception as e:
        # log and exit the handler; avoid calling send/close after connection issues
        print('websocket_threats error:', e)
        return

@app.get("/debug")
def get_debug():
    qsize = shared_frame.frame_queue.qsize()
    with shared_frame.latest_lock:
        latest = shared_frame.latest_annotated
    return {
        "queue_size": qsize,
        "latest_annotated_is_none": latest is None,
        "latest_annotated_size": len(latest) if latest else 0
    }