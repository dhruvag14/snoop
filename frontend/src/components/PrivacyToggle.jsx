import { useEffect, useState } from 'react'

export default function PrivacyToggle(){

  const [enabled, setEnabled] = useState(true)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    fetch('http://127.0.0.1:8000/privacy')
      .then(r => r.json())
      .then(j => {
        setEnabled(Boolean(j.privacy_blur))
      })
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const toggle = async () => {
    const newVal = !enabled
    try{
      await fetch('http://127.0.0.1:8000/privacy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ privacy_blur: newVal })
      })
      setEnabled(newVal)
    }catch(e){
      console.log('privacy toggle error', e)
    }
  }

  return (
    <div style={{
      background: '#071127',
      border: '1px solid #13233d',
      borderRadius: 12,
      padding: 12,
      color: 'white'
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <div style={{ color: '#67e8f9', fontWeight: '600' }}>Privacy</div>
          <div style={{ color: '#94a3b8', fontSize: 12 }}>{loading ? 'loading...' : (enabled ? 'Face blur: ON' : 'Face blur: OFF')}</div>
        </div>
        <button onClick={toggle} style={{
          background: enabled ? '#10b981' : '#334155',
          color: 'white',
          border: 'none',
          padding: '8px 12px',
          borderRadius: 8,
          cursor: 'pointer'
        }}>{enabled ? 'ON' : 'OFF'}</button>
      </div>
    </div>
  )

}
