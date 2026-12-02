import { useEffect, useRef } from 'react'

// A right-click menu at a screen point. Escape, a click elsewhere, or picking an item closes it.
// An item with no action shows, disabled.
export function Menu({ x, y, items, onClose }: { x: number; y: number; items: [string, (() => void) | null][]; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const away = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) onClose() }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('pointerdown', away)
    window.addEventListener('keydown', esc)
    return () => { window.removeEventListener('pointerdown', away); window.removeEventListener('keydown', esc) }
  }, [onClose])
  return (
    <div className="items context" role="menu" ref={ref} style={{ left: x, top: y }}>
      {items.map(([label, act]) => <button key={label} role="menuitem" disabled={!act} onClick={() => { onClose(); act?.() }}>{label}</button>)}
    </div>
  )
}
