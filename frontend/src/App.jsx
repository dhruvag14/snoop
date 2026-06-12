import { useEffect, useRef, useState } from 'react'

import Navbar from './components/Navbar'
import StatsCard from './components/StatsCard'
import EventLog from './components/EventLog'
import IncidentsPanel from './components/IncidentsPanel'
import ZoneEditor from './components/ZoneEditor'
import PrivacyToggle from './components/PrivacyToggle'

const API = 'http://127.0.0.1:8000'

export default function App() {

  const videoRef    = useRef(null)
  const canvasRef   = useRef(null)
  const sendingRef  = useRef(false)
  const captureRef  = useRef(null)   // setInterval id for frame capture+upload
  const pollRef     = useRef(null)   // setInterval id for /latest_frame display
  const threatRef   = useRef(null)   // setInterval id for /threats polling

  const [threats,   setThreats]   = useState([])
  const [liveFrame, setLiveFrame] = useState(null)   // blob URL of latest annotated JPEG
  const [streaming, setStreaming] = useState(false)
  const [status,    setStatus]    = useState('Waiting for screen share...')

  // ── Poll /threats every 2 seconds (replaces WebSocket) ──────────────────
  useEffect(() => {
    const poll = async () => {
      try {
        const res  = await fetch(`${API}/threats`)
        const data = await res.json()
        if (Array.isArray(data)) setThreats(data)
      } catch (_) {}
    }
    poll()
    threatRef.current = setInterval(poll, 2000)
    return () => clearInterval(threatRef.current)
  }, [])

  // ── Start screen share ───────────────────────────────────────────────────
  const startSharing = async () => {

    // 1. Capture screen stream
    let stream
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false })
    } catch (err) {
      setStatus('Screen share cancelled or denied.')
      return
    }

    // 2. Attach to hidden video element and wait for it to be ready
    const video = videoRef.current
    video.srcObject = stream

    await new Promise((resolve) => {
      if (video.readyState >= 1) {
        resolve()
      } else {
        video.onloadedmetadata = resolve
      }
    })

    await video.play().catch(() => {})

    const vw = video.videoWidth  || 1280
    const vh = video.videoHeight || 720

    // Cap upload resolution — YOLO only needs ~640px; sending 1868px wide frames
    // would fill the queue before the model finishes even one inference on CPU.
    const MAX_UPLOAD_W = 1280
    const scale   = Math.min(1, MAX_UPLOAD_W / vw)
    const uploadW = Math.round(vw * scale)
    const uploadH = Math.round(vh * scale)

    // 3. Set canvas to match stream resolution
    const canvas = canvasRef.current
    canvas.width  = uploadW
    canvas.height = uploadH
    const ctx = canvas.getContext('2d')

    setStreaming(true)
    setStatus(`Capturing ${vw}×${vh} → sending at ${uploadW}×${uploadH} — AI processing...`)

    // 4. Clear old intervals
    clearInterval(captureRef.current)
    clearInterval(pollRef.current)

    // 5. Every 60 ms: draw frame → toBlob → POST /upload_frame
    captureRef.current = setInterval(() => {
      if (sendingRef.current) return
      if (video.readyState < 2)  return

      sendingRef.current = true

      try { ctx.drawImage(video, 0, 0, uploadW, uploadH) }
      catch (_) { sendingRef.current = false; return }

      canvas.toBlob(async (blob) => {
        if (!blob || blob.size < 100) { sendingRef.current = false; return }

        try {
          const fd = new FormData()
          fd.append('file', blob, 'frame.jpg')
          await fetch(`${API}/upload_frame`, { method: 'POST', body: fd })
        } catch (_) {}

        sendingRef.current = false
      }, 'image/jpeg', 0.75)

    }, 60)   // max ~16 fps upload — sendingRef prevents flooding

    // 6. Every 60 ms: GET /latest_frame and display as blob URL
    pollRef.current = setInterval(async () => {
      try {
        const res = await fetch(`${API}/latest_frame`, { cache: 'no-store' })
        if (res.status === 204) return   // no frame yet
        if (!res.ok) return
        const blob   = await res.blob()
        const newUrl = URL.createObjectURL(blob)
        setLiveFrame(prev => {
          if (prev) URL.revokeObjectURL(prev)  // free previous blob memory
          return newUrl
        })
      } catch (_) {}
    }, 60)

    // 7. Clean up when user stops sharing
    stream.getVideoTracks()[0].onended = () => {
      clearInterval(captureRef.current)
      clearInterval(pollRef.current)
      sendingRef.current = false
      setStreaming(false)
      setStatus('Screen share ended.')
    }
  }

  return (
    <div style={{ minHeight: '100vh', background: '#020817', padding: '16px', color: 'white', fontFamily: 'Arial' }}>

      <Navbar />

      {/* Stats row */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '16px', marginTop: '16px' }}>
        <StatsCard title='SYSTEM STATUS'    value={streaming ? 'ACTIVE' : 'STANDBY'} />
        <StatsCard title='PERSONS TRACKED'  value={threats.length} />
        <StatsCard title='HIGH THREATS'     value={threats.filter(t => t.level === 'HIGH').length} />
      </div>

      {/* Main grid */}
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: '16px', marginTop: '16px' }}>

        {/* Left: live feed */}
        <div style={{ background: '#061226', border: '1px solid #13233d', borderRadius: '22px', padding: '18px' }}>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <h2 style={{ color: '#67e8f9', margin: 0 }}>Live Surveillance Feed</h2>
              <p style={{ color: '#64748b', marginTop: '8px' }}>AI-powered Human tracking for suspicious activities</p>
            </div>
            <button
              onClick={startSharing}
              style={{ background: streaming ? '#16a34a' : '#38bdf8', border: 'none', color: 'white',
                       padding: '14px 22px', borderRadius: '14px', fontWeight: 'bold', cursor: 'pointer' }}
            >
              {streaming ? '● Live' : 'Share Screen'}
            </button>
          </div>

          {/* Feed display area */}
          <div style={{ marginTop: '16px', borderRadius: '18px', overflow: 'hidden',
                        border: '2px solid #13233d', background: '#000', position: 'relative' }}>

            {liveFrame ? (
              <img
                src={liveFrame}
                alt="Annotated feed"
                style={{ width: '100%', height: '650px', objectFit: 'contain', display: 'block' }}
              />
            ) : (
              <div style={{ width: '100%', height: '650px', display: 'flex', flexDirection: 'column',
                            alignItems: 'center', justifyContent: 'center', color: '#64748b', gap: 12 }}>
                <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#334155" strokeWidth="1.5">
                  <path d="M15 10l4.553-2.278A1 1 0 0121 8.647v6.706a1 1 0 01-1.447.894L15 14M3 8a2 2 0 012-2h10a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V8z"/>
                </svg>
                <span>{status}</span>
              </div>
            )}
          </div>

        </div>

        {/* Right: sidebar */}
        <div>
          <EventLog logs={threats} />
          <div style={{ height: 12 }} />
          <PrivacyToggle />
          <div style={{ height: 16 }} />
          <IncidentsPanel />
          <div style={{ height: 16 }} />
          <ZoneEditor />
        </div>

      </div>

      {/* Hidden video + canvas for capture — display:none is fine; only CSS size=0 breaks decoding */}
      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        style={{ position: 'fixed', top: '-9999px', left: '-9999px', width: '1px', height: '1px' }}
      />
      <canvas
        ref={canvasRef}
        style={{ display: 'none' }}
      />

    </div>
  )
}
