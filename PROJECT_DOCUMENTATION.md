# AI Behavioral Surveillance System
**Comprehensive Project Documentation**

## 1. Problem Statement

Traditional video surveillance relies heavily on human monitoring, which is prone to fatigue, oversights, and delayed response times. While basic object detection can identify humans, it fails to understand context or behavior, leading to alert fatigue from benign activities. There is a critical need for an automated, intelligent system capable of not just detecting individuals, but analyzing their behavior in real-time to identify suspicious activities—such as loitering, unauthorized intrusions, and potential crowd-related risks—thereby proactively mitigating threats before they escalate.

---

## 2. Project Overview

The **AI Behavioral Surveillance System** is a real-time, intelligent surveillance platform that leverages advanced computer vision to perform human detection, persistent multi-person tracking, behavioral threat scoring, and loitering detection. 

Unlike traditional object detection systems that simply identify objects, this system focuses on **behavioral analytics and suspicious activity monitoring**. It integrates a **FastAPI backend** running YOLOv8 and ByteTrack with an interactive **React frontend** dashboard to visualize real-time threat analysis, generate incidents, and trigger alerts.

---

## 3. Feature List

- **Real-Time Human Detection:** Utilizes YOLOv8 to accurately detect individuals in video streams while filtering out non-human objects to reduce noise.
- **Persistent Multi-Object Tracking:** Employs ByteTrack to assign unique, persistent IDs to individuals across frames, even through temporary occlusions.
- **Behavioral Threat Scoring:** Dynamically assigns and escalates threat levels (LOW, MEDIUM, HIGH) based on loitering duration, restricted zone intrusion, and behavioral patterns.
- **Customizable Monitoring Zones:** Allows operators to draw and configure specific polygon zones with independent rules (e.g., restricted access, loitering thresholds).
- **Automated Incident Logging:** Records all critical events into an SQLite database with timestamps, threat levels, and tracking IDs.
- **Smart Snapshot & Clip Extraction:** Automatically captures privacy-blurred snapshots and extracts short video clips (pre and post-event) during high-threat incidents.
- **Privacy-Preserving Blur:** Integrates Haar-cascade face blurring on saved snapshots to comply with privacy regulations.
- **Live Interactive Dashboard:** Provides a React-based frontend for real-time video streaming, threat polling, and historical incident review.
- **Crowd Density Alerts:** Automatically triggers visual warnings if the number of tracked individuals exceeds a configured threshold.

---

## 4. System Architecture

The project follows a decoupled client-server architecture with dedicated background threads for intensive computer vision processing:

1. **Input Layer**: Web browser captures screen or camera feed and sends it to the backend via REST endpoints. Alternatively, the CLI script processes pre-recorded `.mp4` video files.
2. **Backend Engine (FastAPI)**: Receives frames, manages state, and coordinates inference.
3. **Computer Vision Pipeline**:
   - **Detection**: Ultralytics YOLOv8 (identifying only humans).
   - **Tracking**: ByteTrack (assigning persistent IDs across frames).
4. **Behavioral Analysis Engine**: Analyzes tracking data to determine loitering, calculate threat scores, and escalate threat levels.
5. **Data Persistence**: SQLite database (`events.db`) for logging incidents, coupled with automated snapshot and short MP4 clip extraction for high threats.
6. **Frontend Dashboard (React/Vite)**: Polls threat states, streams annotated video via multipart responses, and visualizes incidents.

---

## 5. System Workflow

1. **Video Ingestion:** The system captures live video frames via a webcam/screen-share from the frontend or reads a pre-recorded `.mp4` file.
2. **Preprocessing & Queueing:** Frames are queued in a thread-safe buffer (`shared_frame.py`) to decouple the web server from the heavy computer vision inference loop.
3. **Inference (Detection & Tracking):** A background worker thread extracts the latest frame, passes it to YOLOv8 for human bounding box detection, and uses ByteTrack to update persistent person IDs.
4. **Behavioral Analysis:** The bottom-center coordinates of each tracked person are mapped against defined geometric zones. Time spent in these zones is calculated to determine loitering and intrusion states.
5. **Threat Scoring & Alert Generation:** Based on the analysis, a threat score is generated. If the score breaches the 'HIGH' threshold, an incident is triggered.
6. **Data Persistence & Media Extraction:** The incident is saved to the SQLite database. Concurrently, a snapshot is taken (with optional face blur), and a separate thread begins buffering frames to generate a short MP4 clip of the event.
7. **Frontend Streaming:** The annotated frame, complete with bounding boxes, threat levels, trails, and tracking IDs, is streamed back to the React dashboard via a multipart response, alongside a WebSocket/REST feed of active threats.

---

## 6. Directory Structure & Core Components

```text
Human-tracking-on-camera/
│
├── backend/                        # FastAPI Backend Application
│   ├── app.py                      # Main API server, routing, and background thread orchestration
│   ├── db.py                       # SQLite database operations for event tracking
│   ├── check_db.py                 # Utility script to check database health
│   ├── shared_frame.py             # Thread-safe frame queue & buffer sharing
│   ├── threat_state.py             # In-memory storage for active threats
│   ├── zones.json                  # Camera tuning settings, custom zones, and application config
│   ├── yolov8n.pt                  # Default YOLOv8 weights
│   ├── snapshots/                  # Auto-generated incident snapshots and short video clips
│   │
│   └── detector/                   # Core Computer Vision Module
│       ├── inference.py            # YOLOv8 + ByteTrack inference pipeline
│       ├── threat_analysis.py      # Logic for scoring threats and analyzing behavior
│       └── scene_profile.py        # Utilities for managing and applying CCTV profiles
│
├── frontend/                       # React + Vite Frontend Dashboard
│   ├── src/                        # Source code for React components (Navbar, StatsCard, EventLog, App)
│   ├── package.json                # NPM dependencies
│   ├── vite.config.js              # Vite bundler configuration
│   └── tailwind.config.cjs         # Tailwind CSS styling configuration
│
├── main.py                         # CLI script for processing pre-recorded videos (batch processing)
├── run.py                          # Startup script to simultaneously launch Backend & Frontend
├── requirements.txt                # Python dependencies
└── README.md                       # Brief project summary and installation guide
```

---

## 7. Key Subsystems and Logic

### 7.1. Detection & Tracking (`backend/detector/inference.py`)
- **YOLOv8** identifies bounding boxes of class `0` (person).
- **ByteTrack** associates bounding boxes between frames to assign persistent `track_id`s.
- Supports tuning parameters like confidence threshold, IoU threshold, max detections, and inference image size directly from `zones.json`.

### 7.2. Behavioral Threat Scoring (`backend/detector/threat_analysis.py`)
Each tracked person starts with a low threat score, which dynamically adjusts based on:
1. **Continuous Presence / Loitering**: The longer a person stays in the frame, the higher the score.
2. **Behavioral Escalation**: If the individual remains within restricted/monitored zones for an extended duration, the system escalates their threat level.
- **Threat Levels**: `LOW`, `MEDIUM`, `HIGH`.
- **Activities**: `NORMAL`, `LOITERING`, `SUSPICIOUS`.

### 7.3. Zone Management & Intrusion (`backend/zones.json` & `main.py`)
- Custom geometric zones can be drawn and assigned specific parameters (e.g., loitering thresholds, restricted status).
- The pipeline checks if the bottom-center coordinate of a bounding box falls within a polygon.
- Intrusions into restricted areas or loitering beyond a specified threshold trigger event logs and elevate threat scores.

### 7.4. Event Logging & Snapshot Extraction (`backend/app.py` & `backend/db.py`)
- **Database**: SQLite `events.db`.
- When a `HIGH` threat is detected, the `app.py` background worker executes a cooldown-gated save to the database.
- **Snapshots & Video Clips**: 
  - Captures an annotated `.jpg` snapshot of the frame.
  - Spins up an asynchronous worker to record a short MP4 clip (e.g., 3 seconds before and 3 seconds after the incident).
- **Privacy Blur**: Configurable Haar-cascade-based face blurring applied to snapshots before saving, ensuring GDPR/privacy compliance.
- **Cleanup Worker**: Automatically prunes stale snapshots based on retention policies to manage disk space.

### 7.5. Batch CLI Pipeline (`main.py`)
For scenarios where real-time analysis is not required, `main.py` processes pre-recorded `.mp4` files.
- Reads custom configurations from `.json` files (e.g., `config_mot17.json`).
- Outputs an annotated video (`output.mp4`) and exports incident logs to both `.json` and `.csv` formats.
- Supports optional YOLOv8-pose estimation to detect "FALLEN" vs "STANDING" states.

### 7.6. Frontend Visualization (`frontend/`)
The interactive React application provides:
1. **Video Streaming**: Renders the multipart JPEG stream `/video_feed`.
2. **Live Threat Feed**: Connects via WebSockets or REST to fetch real-time threat events.
3. **Incident Management**: Allows users to review logged events, view auto-extracted snapshots/clips, and delete old logs.
4. **Configuration Settings**: Exposes privacy controls and CCTV tuning options via API endpoints.

---

## 8. CCTV Tuning and Configuration (`zones.json`)

The system highly relies on `backend/zones.json` (or CLI config files) to dynamically adjust behavior without requiring source code modifications. Key properties include:

* `model_name`: Detection weight file (e.g., `yolov8n.pt`, `yolov8s.pt`).
* `confidence_threshold`: Minimum confidence for YOLO detections.
* `iou_threshold`: IoU value for ByteTrack persistence.
* `imgsz`: Inference resolution (higher = better detection of small/distant people, lower = faster inference).
* `frame_queue_size`: Number of frames buffered before dropping old ones.
* `crowd_threshold`: Sensitivity for crowd density warnings (e.g., alert if 5+ people are detected simultaneously).
* `clip_pre_seconds` / `clip_post_seconds`: Defines the window for automatic MP4 incident extraction.
* `zones`: Array of polygon definitions, tracking names, coordinates, and restriction rules.

---

## 9. Output and Results

The system produces several forms of output to assist security operators and analysts:

- **Live Annotated Feed:** A real-time video stream displayed on the dashboard, overlaying bounding boxes, tracking IDs, current threat levels (color-coded), trajectory trails, and custom zone polygons.
- **Event Database (`events.db`):** A structured log of all incidents, detailing the timestamp, tracked ID, threat score, event type (e.g., "LOITERING DETECTED"), and references to saved media.
- **Incident Snapshots (`/snapshots/*.jpg`):** High-quality, privacy-compliant images capturing the exact frame a HIGH threat was triggered.
- **Video Evidence Clips (`/snapshots/*.mp4`):** Short video segments (e.g., 3 seconds before and after the event) providing necessary context leading up to and following the incident.
- **Batch Processing Reports (CLI Mode):** When running `main.py` on pre-recorded footage, the system outputs an annotated video (`output.mp4`) alongside structured `events.json` and `events.csv` files containing frame-by-frame event data for all tracked individuals.

---

## 10. How to Run the System

### Installation
```bash
# Clone the repository
# Create and activate a Python virtual environment
python -m venv venv
# Windows: venv\Scripts\activate | Unix: source venv/bin/activate

# Install Backend dependencies
pip install -r requirements.txt

# Install Frontend dependencies
cd frontend
npm install
cd ..
```

### Running the Live Platform
Use the integrated runner script to spawn both backend (FastAPI) and frontend (Vite/React) processes concurrently:
```bash
python run.py
```
- **Backend API**: `http://127.0.0.1:8000`
- **Frontend App**: `http://localhost:5173`

### Running the CLI Pipeline (Batch Video Processing)
```bash
python main.py --input video.mp4 --config config_ucf_counter.json --output_vid test_out.mp4 --output_log test_events.json
```
*(Optional: add `--pose` flag to enable keypoint-based pose estimation for fall detection).*

---

## 11. Future Roadmap and Enhancements
- Enhanced pose estimation integration in the real-time pipeline.
- Specialized models for violence, weapon, or theft detection.
- Multi-camera integration allowing central dashboard aggregation.
- Real-time alert notifications via SMS / Email or Webhooks.
