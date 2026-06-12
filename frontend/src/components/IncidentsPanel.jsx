import { useEffect, useState } from 'react'

export default function IncidentsPanel() {
  const [events, setEvents] = useState([])
  const [playingClip, setPlayingClip] = useState(null)

  useEffect(() => {
    const fetchEvents = async () => {
      try {
        const res = await fetch('http://127.0.0.1:8000/events')
        const data = await res.json()
        setEvents(data)
      } catch (e) {
        console.log('fetch events error', e)
      }
    }

    fetchEvents()

    const iv = setInterval(fetchEvents, 5000)
    return () => clearInterval(iv)
  }, [])

  const deleteSnapshot = async (snapshot_path) => {
    if (!window.confirm('Delete this snapshot image?')) return
    try {
      await fetch('http://127.0.0.1:8000/admin/delete_snapshot', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ snapshot_path })
      })
      // refresh
      const res = await fetch('http://127.0.0.1:8000/events')
      const data = await res.json()
      setEvents(data)
    } catch (e) {
      console.log('delete snapshot error', e)
    }
  }

  const deleteEvent = async (id) => {
    if (!window.confirm('Delete this incident (DB record)?')) return
    try {
      await fetch('http://127.0.0.1:8000/admin/delete_event', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id })
      })
      const res = await fetch('http://127.0.0.1:8000/events')
      const data = await res.json()
      setEvents(data)
    } catch (e) {
      console.log('delete event error', e)
    }
  }

  const clearAllIncidents = async () => {
    if (!window.confirm('Delete all incidents, snapshots, and clips?')) return
    try {
      await fetch('http://127.0.0.1:8000/admin/clear_events', {
        method: 'POST'
      })
      setPlayingClip(null)
      const res = await fetch('http://127.0.0.1:8000/events')
      const data = await res.json()
      setEvents(data)
    } catch (e) {
      console.log('clear incidents error', e)
    }
  }

  return (
    <div style={{ background: '#071827', border: '1px solid #13233d', borderRadius: 16, padding: 12, color: 'white' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
        <h3 style={{ marginTop: 0 }}>Incidents</h3>
        <button onClick={clearAllIncidents} style={{ background: '#dc2626', color: 'white', border: 'none', padding: '8px 10px', borderRadius: 8, cursor: 'pointer' }}>Clear All</button>
      </div>
      <div style={{ maxHeight: 600, overflowY: 'auto' }}>
        {events.length === 0 && <p style={{ color: '#64748b' }}>No incidents</p>}
        {events.map(ev => (
          <div key={ev.id} style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 8 }}>
                {ev.snapshot_path ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <img src={`http://127.0.0.1:8000${ev.snapshot_path}`} alt="snap" style={{ width: 120, height: 80, objectFit: 'cover', borderRadius: 6 }} />
                <div style={{ display: 'flex', gap: 8 }}>
                  <button onClick={() => deleteSnapshot(ev.snapshot_path)} style={{ background: '#ef4444', color: 'white', border: 'none', padding: '6px 8px', borderRadius: 6, cursor: 'pointer' }}>Delete</button>
                  <button onClick={() => deleteEvent(ev.id)} style={{ background: '#f97316', color: 'white', border: 'none', padding: '6px 8px', borderRadius: 6, cursor: 'pointer' }}>Delete Event</button>
                </div>
              </div>
            ) : (
              <div style={{ width: 120, height: 80, background: '#0b1220', borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <span style={{ color: '#64748b' }}>No image</span>
              </div>
            )}

            <div style={{ flex: 1 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ fontWeight: 'bold' }}>{ev.activity} ({ev.level})</div>
                <div style={{ color: '#94a3b8', fontSize: 12 }}>{new Date(ev.ts * 1000).toLocaleString()}</div>
              </div>

              {ev.clip_path && (
                <div style={{ marginTop: 8 }}>
                  {playingClip === ev.clip_path ? (
                    <div>
                      <video autoPlay controls style={{ width: 320, borderRadius: 8 }} src={`http://127.0.0.1:8000${ev.clip_path}`} />
                      <div style={{ marginTop: 6 }}>
                        <button onClick={() => setPlayingClip(null)} style={{ background: '#334155', color: 'white', border: 'none', padding: '6px 8px', borderRadius: 6, cursor: 'pointer' }}>Close</button>
                      </div>
                    </div>
                  ) : (
                    <button onClick={() => setPlayingClip(ev.clip_path)} style={{ background: '#06b6d4', color: 'white', border: 'none', padding: '6px 8px', borderRadius: 6, cursor: 'pointer' }}>Play Clip</button>
                  )}
                </div>
              )}

            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
