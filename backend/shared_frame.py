from queue import Queue, Empty, Full
from threading import Lock
from collections import deque
import time

# Recent raw frames buffer used for clip extraction: stores (ts, bgr_frame)
recent_frames = None
recent_lock = Lock()


def set_buffer_capacity(capacity: int):
	global recent_frames
	with recent_lock:
		recent_frames = deque(maxlen=capacity)


def add_raw_frame(ts: float, frame):
	"""Add a raw BGR `frame` (numpy array) with timestamp `ts` to buffer."""
	global recent_frames
	if recent_frames is None:
		return
	with recent_lock:
		recent_frames.append((ts, frame.copy()))


def get_frames_in_range(start_ts: float, end_ts: float):
	"""Return a list of frames (numpy arrays) whose timestamps are within [start_ts, end_ts]."""
	global recent_frames
	if recent_frames is None:
		return []
	with recent_lock:
		items = list(recent_frames)
	return [f for (t, f) in items if t >= start_ts and t <= end_ts]

# Incoming raw frames are placed here by the API
frame_queue = Queue(maxsize=16)

# Latest annotated frame (JPEG bytes) produced by the worker
latest_annotated = None
latest_lock = Lock()

# Small helper to push a frame into the queue without blocking indefinitely
def enqueue_frame(frame_bytes, timeout=0.5):
	try:
		frame_queue.put_nowait(frame_bytes)
		return True
	except Full:
		try:
			frame_queue.get_nowait()
		except Empty:
			pass
		try:
			frame_queue.put_nowait(frame_bytes)
			return True
		except Exception:
			return False
	except Exception:
		try:
			frame_queue.put(frame_bytes, timeout=timeout)
			return True
		except Exception:
			return False


def set_queue_capacity(maxsize: int):
	global frame_queue
	if maxsize < 1:
		maxsize = 1
	frame_queue = Queue(maxsize=maxsize)