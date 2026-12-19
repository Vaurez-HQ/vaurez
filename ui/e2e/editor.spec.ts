import { copyFileSync, existsSync, readFileSync, writeFileSync } from 'node:fs'
import { basename, join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

// The folder `vz edit` serves (made by playwright.config.ts). Each test works on its own file.
const dir = process.env.VZ_E2E_DIR!
const path = (file: string) => join(dir, file)
const read = (file: string) => JSON.parse(readFileSync(path(file), 'utf8'))
// A copy of mm1 (four blocks in a line, three connections) under a new name.
const mm1 = (file: string) => { copyFileSync(path('mm1.vz.json'), path(file)); return file }

const node = (page: Page, id: string) => page.locator(`.react-flow__node[data-id="${id}"]`)
const nodes = (page: Page) => page.locator('.react-flow__node')
const edges = (page: Page) => page.locator('.react-flow__edge')
async function open(page: Page, file: string, blocks: number) {
  await page.goto(`/?file=${encodeURIComponent(file)}`)
  await expect(nodes(page)).toHaveCount(blocks)
}
// Answers the next prompt or confirm.
const answer = (page: Page, text?: string) => page.once('dialog', (d) => void d.accept(text))
async function fileMenu(page: Page, item: string) {
  await page.getByText('File', { exact: true }).click()
  await page.getByRole('button', { name: item, exact: true }).click()
}

test('start screen to a new model', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: new RegExp(basename(dir)) })).toBeVisible()
  await expect(page.getByRole('link', { name: 'mm1' }).first()).toBeVisible()
  answer(page, 'fresh')
  await page.getByRole('button', { name: 'New model' }).click()
  await expect(page).toHaveURL(/file=fresh\.vz\.json/)
  await expect(page.getByText('Drag a block from the left onto the canvas.')).toBeVisible()
  await expect(page).toHaveTitle('fresh.vz.json')
  expect(existsSync(path('fresh.vz.json'))).toBe(true)
})

test('add two blocks, connect them, save, reload', async ({ page }) => {
  await page.goto('/?file=build.vz.json') // missing: opens empty, made on the first save
  const pane = page.locator('.react-flow__pane')
  await expect(pane).toBeVisible()
  await page.getByRole('button', { name: 'Source', exact: true }).dragTo(pane, { targetPosition: { x: 150, y: 150 } })
  await page.getByRole('button', { name: 'Sink', exact: true }).dragTo(pane, { targetPosition: { x: 500, y: 150 } })
  await expect(nodes(page)).toHaveCount(2)
  await node(page, 'source').locator('.react-flow__handle.source').dragTo(node(page, 'sink').locator('.react-flow__handle.target'))
  await expect(edges(page)).toHaveCount(1)
  await expect(page).toHaveTitle('*build.vz.json')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('saved', { exact: true })).toBeVisible()
  expect(read('build.vz.json').connections).toEqual([{ from: 'source', out: 'out', to: 'sink', in: 'inp' }])
  await page.reload()
  await expect(nodes(page)).toHaveCount(2)
  await expect(edges(page)).toHaveCount(1)
  await expect(page).toHaveTitle('build.vz.json')
})

test('save as, then rename', async ({ page }) => {
  await open(page, mm1('as.vz.json'), 4)
  answer(page, 'as-copy')
  await fileMenu(page, 'Save as')
  await expect(page).toHaveURL(/file=as-copy\.vz\.json/)
  await expect(nodes(page)).toHaveCount(4)
  expect(read('as-copy.vz.json').name).toBe('mm1')
  answer(page, 'sub/renamed')
  await fileMenu(page, 'Rename')
  await expect(page).toHaveURL(/file=sub%2Frenamed\.vz\.json/)
  await expect(nodes(page)).toHaveCount(4)
  expect(existsSync(path('as-copy.vz.json'))).toBe(false)
  expect(read('sub/renamed.vz.json').blocks).toHaveLength(4)
})

test('auto save writes the file a moment after an edit', async ({ page }) => {
  const file = mm1('auto.vz.json')
  await open(page, file, 4)
  await page.getByLabel('Auto save').check()
  await page.getByRole('button', { name: 'Hold', exact: true }).click()
  await expect(nodes(page)).toHaveCount(5)
  await expect(page.getByText('saved', { exact: true })).toBeVisible()
  expect(read(file).blocks.map((b: { id: string }) => b.id)).toContain('hold')
})

test('a draft from before is offered and restored', async ({ page }) => {
  const file = mm1('draft.vz.json')
  await open(page, file, 4)
  await page.getByRole('button', { name: 'Hold', exact: true }).click()
  await expect(nodes(page)).toHaveCount(5)
  page.on('dialog', (d) => void d.accept()) // the browser's "leave this page?"
  await page.reload()
  await expect(nodes(page)).toHaveCount(4)
  await expect(page.getByText('This file has unsaved edits from before')).toBeVisible()
  await page.getByRole('button', { name: 'Restore' }).click()
  await expect(nodes(page)).toHaveCount(5)
  await expect(page.getByText('unsaved edits', { exact: true })).toBeVisible()
  expect(read(file).blocks).toHaveLength(4) // a restore does not save
})

test('run, then Replay on the editor positions, then Results', async ({ page }) => {
  await open(page, mm1('run.vz.json'), 4)
  // put the sink far below the line, where no automatic layout would
  const d = (await node(page, 'done').boundingBox())!
  await page.mouse.move(d.x + 20, d.y + 10)
  await page.mouse.down()
  await page.mouse.move(d.x + 20, d.y + 250, { steps: 10 })
  await page.mouse.up()
  await expect(page.getByText('unsaved edits', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Run' }).click()
  const replay = page.getByRole('button', { name: 'Replay' })
  await expect(replay).toHaveClass('on', { timeout: 60_000 })
  const shown = page.locator('.tab .react-flow__node')
  await expect(shown).toHaveCount(4)
  const box = async (id: string) => (await page.locator(`.tab .react-flow__node[data-id="${id}"]`).boundingBox())!
  expect((await box('done')).y).toBeGreaterThan((await box('server')).y + 50)
  await page.getByRole('button', { name: 'Results' }).click()
  await expect(page.frameLocator('iframe[title="Results"]').getByText('arrivals').first()).toBeVisible()
})

test('the right-click menu', async ({ page }) => {
  await open(page, mm1('menu.vz.json'), 4)
  await node(page, 'queue').click({ button: 'right' })
  for (const item of ['Duplicate', 'Copy', 'Cut', 'Delete']) await expect(page.getByRole('menuitem', { name: item })).toBeVisible()
  await page.getByRole('menuitem', { name: 'Duplicate' }).click()
  await expect(node(page, 'queue_2')).toBeVisible()
  await expect(page.getByRole('menu')).toHaveCount(0)

  // a connection: Delete. Aimed at the middle of the line itself: a straight line has a box of no
  // height, which Playwright will not click.
  const mid = await page.locator('.react-flow__edge[data-id="arrivals.out"] path').first().evaluate((p: SVGPathElement) => {
    const at = p.getPointAtLength(p.getTotalLength() / 2)
    const m = p.getScreenCTM()!
    return { x: at.x * m.a + m.e, y: at.y * m.d + m.f }
  })
  await page.mouse.click(mid.x, mid.y, { button: 'right' })
  await page.getByRole('menuitem', { name: 'Delete' }).click()
  await expect(edges(page)).toHaveCount(2)

  // empty canvas: the menu, and Escape closes it
  const pane = page.locator('.react-flow__pane')
  await pane.click({ button: 'right', position: { x: 20, y: 20 } })
  await expect(page.getByRole('menuitem', { name: 'Paste here' })).toBeEnabled()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('menu')).toHaveCount(0)
  await pane.click({ button: 'right', position: { x: 20, y: 20 } })
  await page.getByRole('menuitem', { name: 'Select all' }).click()
  await expect(page.locator('.react-flow__node.selected')).toHaveCount(5)
  // Tidy layout: the copy, which sat on top of the queue, gets a place of its own
  const overlap = async () => {
    const [a, b] = [(await node(page, 'queue').boundingBox())!, (await node(page, 'queue_2').boundingBox())!]
    return Math.abs(a.x - b.x) < a.width && Math.abs(a.y - b.y) < a.height
  }
  expect(await overlap()).toBe(true)
  await pane.click({ button: 'right', position: { x: 20, y: 20 } })
  await page.getByRole('menuitem', { name: 'Tidy layout' }).click()
  await expect.poll(overlap).toBe(false)
})

test('keys: ? lists the shortcuts; Ctrl+A, Ctrl+X, Ctrl+V', async ({ page }) => {
  await open(page, mm1('keys.vz.json'), 4)
  await page.locator('.react-flow__pane').click({ position: { x: 20, y: 20 } })
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.keyboard.press('ControlOrMeta+a')
  await expect(page.locator('.react-flow__node.selected')).toHaveCount(4)
  await page.keyboard.press('ControlOrMeta+x')
  await expect(nodes(page)).toHaveCount(0)
  await expect(page.getByText('Drag a block from the left onto the canvas.')).toBeVisible()
  await page.keyboard.press('ControlOrMeta+v')
  await expect(nodes(page)).toHaveCount(4)
  await expect(edges(page)).toHaveCount(3)
  // in a text box, Ctrl+A is the box's own
  await page.getByLabel('Search blocks').fill('sink')
  await page.getByLabel('Search blocks').press('ControlOrMeta+a')
  await expect(page.locator('.react-flow__node.selected')).toHaveCount(4) // the pasted ones, still picked
  await expect(page.getByRole('button', { name: 'Source', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Sink', exact: true })).toBeVisible()
})

test('a file changed on disk while there are unsaved edits: the prompt, then Overwrite', async ({ page }) => {
  const file = mm1('stale.vz.json')
  await open(page, file, 4)
  await page.getByRole('button', { name: 'Hold', exact: true }).click()
  await expect(nodes(page)).toHaveCount(5)
  writeFileSync(path(file), JSON.stringify({ ...read(file), name: 'changed elsewhere' }))
  await page.evaluate(() => window.dispatchEvent(new Event('focus'))) // as when a person comes back to the window
  await expect(page.getByText('stale.vz.json changed on disk.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Load the file from disk' })).toBeVisible()
  await page.getByRole('button', { name: 'Overwrite' }).click()
  await expect(page.getByText('saved', { exact: true })).toBeVisible()
  expect(read(file).blocks.map((b: { id: string }) => b.id)).toContain('hold')
})

// The gaps the whole-branch review named.
const hold = async (page: Page) => {
  await page.getByRole('button', { name: 'Hold', exact: true }).click()
  await expect(nodes(page)).toHaveCount(5)
}
const outside = (file: string) => writeFileSync(path(file), JSON.stringify({ ...read(file), name: 'changed elsewhere' }))

test('auto save meeting a file changed on disk stops and asks', async ({ page }) => {
  const file = mm1('auto-stale.vz.json')
  await open(page, file, 4)
  await page.getByLabel('Auto save').check()
  outside(file)
  await hold(page)
  await expect(page.getByText(/Not saved: .*changed on disk/)).toBeVisible()
  await page.waitForTimeout(1500) // a second auto save would have had its turn by now
  expect(read(file).name).toBe('changed elsewhere')
  expect(read(file).blocks).toHaveLength(4)
})

test('a restored draft does not overwrite a file that changed since it was made', async ({ page }) => {
  const file = mm1('draft-stale.vz.json')
  await open(page, file, 4)
  await hold(page)
  page.on('dialog', (d) => void d.accept())
  outside(file)
  await page.reload()
  await expect(page.getByText('the file has changed on disk since they were made')).toBeVisible()
  await page.getByRole('button', { name: 'Restore' }).click()
  await expect(nodes(page)).toHaveCount(5)
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Overwrite' })).toBeVisible()
  expect(read(file).blocks).toHaveLength(4)
})

test('edits made past the draft offer are drafted', async ({ page }) => {
  const file = mm1('draft-past.vz.json')
  await open(page, file, 4)
  await hold(page)
  page.on('dialog', (d) => void d.accept())
  await page.reload()
  await expect(page.getByText('This file has unsaved edits from before')).toBeVisible()
  await page.getByRole('button', { name: 'Sink', exact: true }).click() // ignoring the offer
  await expect(nodes(page)).toHaveCount(5)
  const draft = await page.evaluate(() => Object.entries(localStorage).find(([k]) => k.endsWith(':draft-past.vz.json'))![1])
  expect(JSON.parse(draft).doc.blocks.map((b: { type: string }) => b.type)).toContain('Sink')
})

test('leaving with unsaved edits asks, and No stays', async ({ page }) => {
  await open(page, mm1('leave.vz.json'), 4)
  await hold(page)
  page.once('dialog', (d) => { expect(d.message()).toContain('unsaved edits'); void d.dismiss() })
  await fileMenu(page, 'Open')
  await expect(page).toHaveURL(/file=leave\.vz\.json/)
  await expect(nodes(page)).toHaveCount(5)
})

test('Save as onto a file that exists is refused', async ({ page }) => {
  await open(page, mm1('taken-from.vz.json'), 4)
  mm1('taken.vz.json')
  const before = readFileSync(path('taken.vz.json'), 'utf8')
  await hold(page)
  const said: string[] = []
  page.on('dialog', (d) => { said.push(d.message()); void d.accept(d.type() === 'prompt' ? 'taken' : undefined) })
  await fileMenu(page, 'Save as')
  await expect.poll(() => said.some((m) => m.includes('already exists'))).toBe(true)
  await expect(page).toHaveURL(/file=taken-from\.vz\.json/)
  expect(readFileSync(path('taken.vz.json'), 'utf8')).toBe(before)
})

test('a run belongs to its file: another file does not show it', async ({ page }) => {
  await open(page, mm1('ran.vz.json'), 4)
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 60_000 })
  await open(page, mm1('not-ran.vz.json'), 4)
  await expect(page.getByRole('button', { name: 'Replay' })).toBeDisabled()
  await open(page, 'ran.vz.json', 4)
  await expect(page.getByRole('button', { name: 'Replay' })).toBeEnabled()
})

test('a model with a space replays on its floor, and Flow shows the flowchart', async ({ page }) => {
  copyFileSync(join(import.meta.dirname, '../../examples/dogfood/hospital_floor.vz.json'), path('floor.vz.json'))
  await page.goto('/?file=floor.vz.json')
  await expect(node(page, 'triage')).toBeVisible()
  answer(page) // the trust question: this model holds Python
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 120_000 })
  await expect(page.getByRole('button', { name: 'Floor', exact: true })).toHaveClass('on')
  const floor = page.locator('.floor canvas')
  await expect(floor).toHaveAttribute('data-figures', '0')
  await expect(page.locator('.tab .react-flow__node')).toHaveCount(0)
  await page.getByRole('combobox').first().selectOption('16')
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect.poll(async () => Number(await floor.getAttribute('data-figures')), { timeout: 30_000 }).toBeGreaterThan(0)
  await page.getByRole('button', { name: 'Flow', exact: true }).click()
  await expect(page.locator('.tab .react-flow__node[data-id="triage"]')).toBeVisible()
  await expect(floor).toHaveCount(0)
})

test('the floor draws the model\'s shapes and looks, and a click on a patient opens its journey', async ({ page }) => {
  copyFileSync(join(import.meta.dirname, '../../examples/dogfood/hospital_floor.vz.json'), path('dressed.vz.json'))
  await page.goto('/?file=dressed.vz.json')
  await expect(node(page, 'triage')).toBeVisible()
  answer(page) // one answer covers the model's Python and its drawing's JavaScript
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 120_000 })
  const floor = page.locator('.floor canvas')
  await expect.poll(async () => Number(await floor.getAttribute('data-shapes'))).toBeGreaterThan(10)
  await expect(floor).toHaveAttribute('data-errors', '0')
  // t = 0: one patient, at the door (2, 20) of a floor 60 by 40
  await page.getByRole('combobox').first().selectOption('0.25')
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect.poll(async () => Number(await floor.getAttribute('data-figures')), { timeout: 30_000 }).toBeGreaterThan(0)
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  const at = await floor.evaluate((c: HTMLCanvasElement) => JSON.parse(c.dataset.first ?? 'null'))
  const box = (await floor.boundingBox())!
  await page.mouse.click(box.x + at[0], box.y + at[1])
  await expect(page.getByRole('heading', { name: /^Entity \d+$/ })).toBeVisible()
})

test('draw a floor from nothing, put a block on a place, run, and see it on the floor', async ({ page }) => {
  const file = mm1('drawn.vz.json')
  await open(page, file, 4)
  await page.getByRole('button', { name: 'Point', exact: true }).click() // the floor editor opens from the palette's Space and Presentation chips (stage 3: no Logic | Floor switch)
  await page.getByRole('button', { name: 'Start a floor' }).click()
  const floor = page.locator('.floor canvas')
  const box = (await floor.boundingBox())!
  const tool = (name: string) => page.getByRole('toolbar', { name: 'Floor tools' }).getByRole('button', { name, exact: true }).click()
  await tool('Point')
  await page.mouse.click(box.x + 150, box.y + 300)
  await tool('Area')
  await page.mouse.move(box.x + 350, box.y + 200)
  await page.mouse.down()
  await page.mouse.move(box.x + 550, box.y + 400, { steps: 5 })
  await page.mouse.up()
  await tool('Path')
  await page.mouse.click(box.x + 150, box.y + 300)
  await page.mouse.click(box.x + 250, box.y + 250) // a bend on the way
  await page.mouse.click(box.x + 450, box.y + 300)
  await expect(floor).toHaveAttribute('data-places', '2')
  await expect(floor).toHaveAttribute('data-paths', '1')
  await tool('Select')
  await page.mouse.click(box.x + 360, box.y + 210)
  await expect(page.getByRole('heading', { name: 'Area' })).toBeVisible()
  await page.getByLabel('put a block or pool here').selectOption('queue')
  await expect(page.locator('.panel')).toContainText('queue')
  // undo takes the block off again, redo puts it back: every floor edit is in the history
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(page.locator('.panel')).toContainText('No block or pool is at this place.')
  await page.getByRole('button', { name: 'Redo' }).click()
  await page.keyboard.press('Control+s')
  await expect(page.getByText('saved', { exact: true })).toBeVisible()
  const doc = read(file)
  expect(doc.space.places.map((p: any) => [p.id, p.kind])).toEqual([['point1', 'point'], ['area1', 'area']])
  expect(doc.space.paths).toHaveLength(1)
  expect(doc.space.paths[0]).toMatchObject({ id: 'p1', from: 'point1', to: 'area1' })
  expect(doc.space.paths[0].points).toHaveLength(1)
  expect(doc.blocks.find((b: any) => b.id === 'queue').place).toBe('area1')
  await expect(page.getByText('no problems')).toBeVisible()
  // the run plays on the floor that was drawn
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 60_000 })
  const replay = page.locator('.tab .floor canvas')
  await expect(replay).toBeVisible()
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect.poll(async () => Number(await replay.getAttribute('data-figures')), { timeout: 30_000 }).toBeGreaterThan(0)
})

test('draw a shape, switch a property to JavaScript, and give an entity type a look', async ({ page }) => {
  const file = mm1('shapes.vz.json')
  await open(page, file, 4)
  await page.getByRole('button', { name: 'Rect', exact: true }).click() // the floor editor opens from the palette's Space and Presentation chips (stage 3: no Logic | Floor switch)
  await page.getByRole('button', { name: 'Start a floor' }).click()
  const floor = page.locator('.floor canvas')
  const box = (await floor.boundingBox())!
  const tool = (name: string) => page.getByRole('toolbar', { name: 'Floor tools' }).getByRole('button', { name, exact: true }).click()
  await tool('Rect')
  await page.mouse.move(box.x + 200, box.y + 200)
  await page.mouse.down()
  await page.mouse.move(box.x + 320, box.y + 260, { steps: 4 })
  await page.mouse.up()
  await expect(page.getByRole('heading', { name: 'Shape: rect' })).toBeVisible()
  await page.getByRole('button', { name: 'fill as JavaScript' }).click()
  const code = page.locator('.panel .field', { hasText: /^fill/ }).locator('textarea')
  await code.fill('s.t > 5 ? "red" : "green"')
  await code.blur()
  await tool('Text')
  await page.mouse.click(box.x + 200, box.y + 180)
  await expect(page.getByRole('heading', { name: 'Shape: text' })).toBeVisible()
  // nothing picked: the floor's own settings, with the looks
  await page.keyboard.press('Escape')
  await page.locator('.panel .row', { hasText: 'Entity' }).getByRole('button', { name: 'add a look' }).click()
  await page.keyboard.press('Control+s')
  await expect(page.getByText('saved', { exact: true })).toBeVisible()
  const space = read(file).space
  expect(space.shapes.map((s: any) => s.kind)).toEqual(['rect', 'text'])
  expect(space.shapes[0].fill).toEqual({ js: 's.t > 5 ? "red" : "green"' })
  expect(space.looks.entities.Entity.shapes).toHaveLength(1)
  await expect(page.getByText('no problems')).toBeVisible()
})

test('a background picture is copied beside the model, kept in the file, and shown in the replay', async ({ page }) => {
  const file = mm1('pictured.vz.json')
  await open(page, file, 4)
  await page.getByRole('button', { name: 'Image', exact: true }).click() // the floor editor opens from the palette's Space and Presentation chips (stage 3: no Logic | Floor switch)
  await page.getByRole('button', { name: 'Start a floor' }).click()
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAYAAAD0In+KAAAAEUlEQVR4nGP8z8DwnwEImBgAAw4CAZ0i8PAAAAAASUVORK5CYII=', 'base64')
  await page.getByLabel('background picture').setInputFiles({ name: 'my plan (1).png', mimeType: 'image/png', buffer: png })
  await expect(page.getByText('Background picture')).toBeVisible()
  await expect(page.locator('.panel')).toContainText('my_plan__1_.png') // a safe name: no spaces or brackets
  expect(existsSync(path('my_plan__1_.png'))).toBe(true)
  // a wrong kind of file is refused by the server and said so; the document is not changed
  await page.getByLabel('background picture').setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hi') })
  await expect(page.getByText(/The picture was not added: not a picture name/)).toBeVisible()
  // a place for the queue, so the run has a floor to play on
  const box = (await page.locator('.floor canvas').boundingBox())!
  await page.getByRole('toolbar', { name: 'Floor tools' }).getByRole('button', { name: 'Point', exact: true }).click()
  await page.mouse.click(box.x + 300, box.y + 300)
  await page.getByLabel('put a block or pool here').selectOption('queue')
  await page.keyboard.press('Control+s')
  await expect(page.getByText('saved', { exact: true })).toBeVisible()
  expect(read(file).space.image).toMatchObject({ file: 'my_plan__1_.png', x: 0, y: 0 })
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 60_000 })
  await expect(page.locator('.tab .floor canvas')).toBeVisible()
  await expect(page.locator('.floor-note')).toHaveCount(0) // the picture is to hand
})

test('an agent model replays on its floor with no Flow switch, passengers walk, and a click opens the agent', async ({ page }) => {
  const doc = JSON.parse(readFileSync(join(import.meta.dirname, '../../examples/dogfood/kanjurmarg.vz.json'), 'utf8'))
  doc.run = { until: 10, replications: 1 } // the replay needs one short run
  writeFileSync(path('kanjurmarg.vz.json'), JSON.stringify(doc))
  await page.goto('/?file=kanjurmarg.vz.json')
  answer(page) // the trust question: this model holds Python
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 120_000 })
  await expect(page.getByRole('button', { name: 'Flow', exact: true })).toHaveCount(0)
  const floor = page.locator('.floor canvas')
  await expect(floor).toBeVisible()
  await expect(page.locator('.plot[data-chart="passengers"]')).toBeVisible()
  await page.getByRole('combobox').first().selectOption('0.25')
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect.poll(async () => Number(await floor.getAttribute('data-walking')), { timeout: 30_000 }).toBeGreaterThan(3)
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  const at = await floor.evaluate((c: HTMLCanvasElement) => JSON.parse(c.dataset.first ?? 'null'))
  const box = (await floor.boundingBox())!
  await page.mouse.click(box.x + at[0], box.y + at[1])
  await expect(page.getByRole('heading', { name: /^Passenger \d+$/ })).toBeVisible()
  await expect(page.locator('.drawer')).toContainText('passengers, made at')
  await expect(page.locator('.drawer')).toContainText('route')
})
