// The floor itself: the sheet, places, paths, spots, walls, and labels. One drawing for the
// replay and for the editor, so a floor looks the same where it is made and where it plays.
import { anchor, maps, type PlaceDoc, type Pt, type SpaceDoc } from './geometry'

export interface View { k: number; ox: number; oy: number } // screen = world * k + (ox, oy)
export interface PlaceStyle { visible: boolean; fill: string | null; stroke: string | null; label: string }
export const INK = '#161a21', SOFT = '#6b7482', FAINT = '#cbd0d9', ROOM = '#f1f3f7', TRACK = 'rgb(14 122 98 / 0.13)'

export const defaultStyle = (p: PlaceDoc): PlaceStyle => ({
  visible: true, label: p.id.replace(/_/g, ' '),
  fill: p.kind === 'area' ? ROOM : p.kind === 'line' ? TRACK : null,
  stroke: p.kind === 'area' ? FAINT : p.kind === 'line' ? null : SOFT,
})

export function drawFloor(ctx: CanvasRenderingContext2D, space: SpaceDoc, v: View, step: number, o: {
  style?: (p: PlaceDoc) => PlaceStyle
  note?: (p: PlaceDoc) => string | number | undefined // written after the label, darker: a count, or what stands there
  afterSheet?: () => void // drawn over the sheet and under everything else
  picture?: HTMLImageElement // the background, placed by the space's `image`
} = {}): void {
  const S = ([x, y]: Pt): Pt => [x * v.k + v.ox, y * v.k + v.oy]
  const line = (pts: Pt[]) => {
    ctx.beginPath()
    pts.map(S).forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
  }
  const styles = new Map(space.places.map((p) => [p.id, (o.style ?? defaultStyle)(p)]))
  ctx.lineJoin = ctx.lineCap = 'round'
  if (space.width && space.height) { // the sheet, when the space says how big it is
    const [x, y] = S([0, 0])
    ctx.fillStyle = '#fff'
    ctx.fillRect(x, y, space.width * v.k, space.height * v.k)
  }
  const im = (space as any).image
  if (o.picture && im && o.picture.naturalWidth) { // the background picture, to scale: its width is in the space's unit
    const [x, y] = S([typeof im.x === 'number' ? im.x : 0, typeof im.y === 'number' ? im.y : 0])
    const w = (typeof im.width === 'number' ? im.width : space.width ?? o.picture.naturalWidth) * v.k
    ctx.drawImage(o.picture, x, y, w, (w * o.picture.naturalHeight) / o.picture.naturalWidth)
  }
  o.afterSheet?.()
  const label = (p: PlaceDoc, x: number, y: number) => {
    const text = styles.get(p.id)!.label
    const note = o.note?.(p)
    ctx.textAlign = 'left'
    ctx.fillStyle = SOFT
    ctx.fillText(text, x, y)
    if (note !== undefined && note !== '' && note !== 0) {
      ctx.fillStyle = INK
      ctx.fillText(String(note), x + ctx.measureText(text + ' ').width + 2, y)
    }
  }
  for (const p of space.places) {
    const st = styles.get(p.id)!
    if (p.kind !== 'area' || !st.visible) continue
    const [x, y] = S([p.x!, p.y!])
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.roundRect(x, y, p.w! * v.k, p.h! * v.k, Math.min(8, step * v.k))
    if (st.fill) { ctx.fillStyle = st.fill; ctx.fill() }
    if (st.stroke) { ctx.strokeStyle = st.stroke; ctx.stroke() }
    label(p, x + 2, y - 6)
  }
  ctx.strokeStyle = FAINT // paths: light dashes
  ctx.lineWidth = 1.25
  ctx.setLineDash([4, 5])
  for (const p of maps(space).paths.values()) { line(p.pts); ctx.stroke() }
  ctx.setLineDash([])
  for (const p of space.places) {
    const st = styles.get(p.id)!
    if (!st.visible) continue
    if (p.kind === 'line') {
      if (st.fill) {
        ctx.strokeStyle = st.fill
        ctx.lineWidth = Math.max(6, step * v.k * 1.15)
        line(p.points!)
        ctx.stroke()
      }
      const [x, y] = S(p.points![0])
      label(p, x - 8, y - Math.max(10, step * v.k))
    } else if (p.kind === 'point') {
      const [x, y] = S(anchor(p))
      ctx.lineWidth = 1.25
      ctx.beginPath()
      ctx.arc(x, y, 3, 0, 2 * Math.PI)
      if (st.fill) { ctx.fillStyle = st.fill; ctx.fill() }
      if (st.stroke) { ctx.strokeStyle = st.stroke; ctx.stroke() }
      label(p, x + 7, y - 7)
    }
    ctx.strokeStyle = FAINT
    ctx.lineWidth = 1
    for (const s of p.spots ?? []) {
      const [x, y] = S(s)
      ctx.beginPath()
      ctx.arc(x, y, Math.max(2.5, step * v.k * 0.62), 0, 2 * Math.PI)
      ctx.stroke()
    }
  }
  ctx.strokeStyle = '#434b58'
  ctx.lineWidth = 2
  for (const w of space.walls ?? []) { line(w.points); ctx.stroke() }
}
