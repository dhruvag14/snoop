import { useEffect, useRef, useState } from 'react'

export default function ZoneEditor() {
  const [zones, setZones] = useState([])
  const [profile, setProfile] = useState({})
  const [drawing, setDrawing] = useState(false)
  const [points, setPoints] = useState([])
  
  const [zoneName, setZoneName] = useState('Restricted Zone')
  const [loiterThreshold, setLoiterThreshold] = useState(10)

  const canvasRef = useRef(null)

  useEffect(() => {
    fetchZones()
  }, [])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    
    // Draw existing zones faintly
    zones.forEach(z => {
      if (z.coordinates && z.coordinates.length > 0) {
        ctx.beginPath()
        ctx.moveTo(z.coordinates[0][0], z.coordinates[0][1])
        for (let i = 1; i < z.coordinates.length; i++) {
          ctx.lineTo(z.coordinates[i][0], z.coordinates[i][1])
        }
        ctx.closePath()
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.2)'
        ctx.stroke()
      }
    })

    if (points.length > 0) {
      ctx.beginPath()
      ctx.moveTo(points[0][0], points[0][1])
      for (let i = 1; i < points.length; i++) {
        ctx.lineTo(points[i][0], points[i][1])
      }
      if (points.length >= 3) {
        ctx.closePath()
        ctx.fillStyle = 'rgba(56, 189, 248, 0.3)'
        ctx.fill()
      }
      ctx.strokeStyle = '#38bdf8'
      ctx.lineWidth = 2
      ctx.stroke()
      
      points.forEach(p => {
        ctx.beginPath()
        ctx.arc(p[0], p[1], 4, 0, Math.PI * 2)
        ctx.fillStyle = '#fff'
        ctx.fill()
      })
    }
  }, [points, zones])

  const fetchZones = async () => {
    try {
      const res = await fetch('http://127.0.0.1:8000/zones')
      const data = await res.json()
      setProfile(data || {})
      setZones(data.zones || [])
    } catch (e) { console.log(e) }
  }

  const handleCanvasClick = (e) => {
    if (!drawing) return
    const canvas = canvasRef.current
    const rect = canvas.getBoundingClientRect()
    const scaleX = canvas.width / rect.width
    const scaleY = canvas.height / rect.height
    
    const x = Math.round((e.clientX - rect.left) * scaleX)
    const y = Math.round((e.clientY - rect.top) * scaleY)
    setPoints(p => [...p, [x, y]])
  }

  const startDrawing = () => { 
    setPoints([])
    setDrawing(true)
    setZoneName('Zone ' + (zones.length + 1))
    setLoiterThreshold(10)
  }
  
  const cancelDrawing = () => { 
    setPoints([])
    setDrawing(false) 
  }

  const finishZone = async () => {
    setDrawing(false)
    const newZone = { name: zoneName, coordinates: points, loitering_threshold_seconds: loiterThreshold }
    const updated = [...zones, newZone]
    try {
      await fetch('http://127.0.0.1:8000/zones', {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({
          ...profile,
          zones: updated,
          target_fps: profile.target_fps || 30,
        }),
      })
      setZones(updated)
      setPoints([])
    } catch (e) { console.log(e) }
  }

  const resetZones = async () => {
    if (!window.confirm('Clear all saved zones?')) return
    try {
      await fetch('http://127.0.0.1:8000/admin/reset_zones', {
        method: 'POST'
      })
      await fetchZones()
      setPoints([])
      setDrawing(false)
    } catch (e) {
      console.log('reset zones error', e)
    }
  }

  return (
    <div style={{ background: '#071827', border: '1px solid #13233d', borderRadius: 16, padding: 16, color: 'white' }}>
      <h3 style={{ marginTop: 0, marginBottom: 16 }}>Zone Editor</h3>
      
      {!drawing ? (
        <div style={{ display: 'flex', gap: 8 }}>
          <button onClick={startDrawing} style={{ background: '#06b6d4', color: 'white', border: 'none', padding: '10px 16px', borderRadius: 8, cursor: 'pointer', fontWeight: 'bold' }}>+ Add New Zone</button>
          <button onClick={resetZones} style={{ background: 'transparent', color: '#dc2626', border: '1px solid #dc2626', padding: '10px 16px', borderRadius: 8, cursor: 'pointer' }}>Reset Zones</button>
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12, background: '#0b1e36', padding: 16, borderRadius: 12, border: '1px solid #1e3a8a' }}>
          <div style={{ fontWeight: 'bold', color: '#67e8f9' }}>Drawing Zone... Click canvas to add points</div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <input type="text" value={zoneName} onChange={e => setZoneName(e.target.value)} placeholder="Zone Name" style={{ flex: 1, padding: 8, borderRadius: 6, border: '1px solid #334155', background: '#020817', color: 'white' }} />
            <input type="number" value={loiterThreshold} onChange={e => setLoiterThreshold(Number(e.target.value))} placeholder="Loiter (s)" style={{ width: 80, padding: 8, borderRadius: 6, border: '1px solid #334155', background: '#020817', color: 'white' }} title="Loiter threshold (seconds)" />
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button onClick={finishZone} disabled={points.length < 3} style={{ background: points.length < 3 ? '#334155' : '#16a34a', color: 'white', border: 'none', padding: '10px', borderRadius: 6, cursor: points.length < 3 ? 'not-allowed' : 'pointer', flex: 1, fontWeight: 'bold' }}>Save Zone</button>
            <button onClick={cancelDrawing} style={{ background: '#475569', color: 'white', border: 'none', padding: '10px 16px', borderRadius: 6, cursor: 'pointer' }}>Cancel</button>
          </div>
        </div>
      )}

      <div style={{ marginTop: 16 }}>
        <div style={{ color: '#94a3b8', fontSize: 14, marginBottom: 8 }}>Existing zones:</div>
        {zones.length === 0 && <div style={{ color: '#475569', fontSize: 13 }}>No zones saved yet.</div>}
        {zones.map((z, idx) => (
          <div key={idx} style={{ padding: '4px 0', fontSize: 14, display: 'flex', justifyContent: 'space-between' }}>
            <span><span style={{ color: '#38bdf8' }}>■</span> {z.name}</span>
            <span style={{ color: '#64748b' }}>{z.loitering_threshold_seconds}s</span>
          </div>
        ))}
      </div>

      <div style={{ marginTop: 16 }}>
        <canvas
          ref={canvasRef}
          width={1280}
          height={720}
          onClick={handleCanvasClick}
          style={{ width: '100%', height: 'auto', aspectRatio: '16/9', background: '#020817', border: '2px solid #1e293b', borderRadius: 12, cursor: drawing ? 'crosshair' : 'default', display: 'block' }}
        />
      </div>
    </div>
  )
}
