// Browser tests for the agent layer's editor (stage 3): the Model tree, the palette's sections,
// one canvas per agent type, properties in sections, the bottom dock. Same server and folder as
// editor.spec.ts (playwright.config.ts).
import { execFileSync } from 'node:child_process'
import { copyFileSync, existsSync, readdirSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { addChart, addData, asMeant } from './analysis.ts'

const dir = process.env.VZ_E2E_DIR!
const repo = join(import.meta.dirname, '../..')
const path = (file: string) => join(dir, file)
const read = (file: string) => JSON.parse(readFileSync(path(file), 'utf8'))
const answer = (page: Page) => page.once('dialog', (d) => void d.accept())
const unplacedData = (d: Record<string, any>) => Object.fromEntries(Object.entries(d).filter(([k]) => k !== 'x' && k !== 'y'))

const chip = (page: Page, name: string) => page.locator('.dock.left').getByRole('button', { name, exact: true })
const field = (page: Page, label: string) => page.locator('.panel').getByLabel(label, { exact: true })
const head = (page: Page) => page.locator('.panel .panel-head h3')
async function type(page: Page, label: string, text: string) {
  const f = field(page, label)
  await f.fill(text)
  if (await f.evaluate((el) => el.tagName === 'TEXTAREA')) await f.blur()
  else await f.press('Enter')
}
// A labelled field of the floor's panel, whose inputs carry no label of their own.
const floorField = (page: Page, name: string) =>
  page.locator('.panel .field').filter({ has: page.locator('.field-name', { hasText: new RegExp(`^${name}$`) }) }).locator('input').first()
async function save(page: Page) {
  await page.keyboard.press('ControlOrMeta+s')
  await expect(page.locator('.state')).toHaveText('saved')
}

test('every example opens, is clicked through, saves, and stays byte for byte as it was', async ({ page }) => {
  const files = ['examples', 'examples/dogfood'].flatMap((d) => readdirSync(join(repo, d)).filter((f) => f.endsWith('.vz.json')).map((f) => join(d, f)))
  expect(files.length).toBeGreaterThanOrEqual(10)
  for (const f of files) {
    const name = `rt-${f.split('/').pop()}`
    copyFileSync(join(repo, f), path(name))
    const before = readFileSync(path(name))
    await page.goto(`/?file=${encodeURIComponent(name)}`)
    await expect(page.locator('.state')).toHaveText('saved')
    await page.getByRole('tab', { name: 'Model' }).click()
    await page.locator('.tree .tree-row').nth(2).click() // the first member of Main's first group
    for (const t of await page.getByRole('tablist', { name: 'Agent types' }).getByRole('tab').all()) await t.click()
    await page.getByRole('tab', { name: 'Console' }).click()
    await page.getByRole('tab', { name: 'Palette' }).click()
    await page.keyboard.press('ControlOrMeta+s')
    await page.waitForTimeout(300)
    expect(readFileSync(path(name)).equals(before), `${f} changed on disk`).toBe(true)
  }
})

test('add a parameter, a function, an agent type, and a population from the palette; select them from the tree', async ({ page }) => {
  copyFileSync(path('mm1.vz.json'), path('elements.vz.json'))
  await page.goto('/?file=elements.vz.json')
  await chip(page, 'Parameter').click()
  await expect(head(page)).toHaveText('parameter - Parameter')
  await expect(page.locator('.react-flow__node[data-id="params.parameter"]')).toBeVisible()
  await type(page, 'name', 'rate')
  await type(page, 'default', '2.5')
  await chip(page, 'Function').click()
  await type(page, 'name', 'double')
  await type(page, 'arguments', 'x')
  await type(page, 'body', 'return 2 * x * self.rate')
  await chip(page, 'Population').click()
  await expect(page.getByRole('tabpanel', { name: 'Problems' })).toContainText('populations.population')
  await chip(page, 'Agent type').click()
  await expect(page.getByRole('tab', { name: 'MyAgent', exact: true })).toHaveAttribute('aria-selected', 'true')
  await expect(chip(page, 'Source')).toHaveAttribute('aria-disabled', 'true') // blocks belong on Main
  await chip(page, 'Variable').click()
  await expect(page.locator('.react-flow__node[data-id="agents.MyAgent.vars.variable"]')).toBeVisible()
  await page.getByRole('tab', { name: 'Main' }).click()
  await page.getByRole('tab', { name: 'Model' }).click()
  await page.locator('.tree').getByText('population', { exact: true }).click()
  await expect(head(page)).toHaveText('population - Population')
  await field(page, 'agent type').selectOption('MyAgent')
  await expect(page.getByRole('tabpanel', { name: 'Problems' })).toHaveText('Nothing to fix.')
  await page.locator('.tree').getByText('rate', { exact: true }).click()
  await expect(head(page)).toHaveText('rate - Parameter')
  await save(page)
  const doc = read('elements.vz.json')
  expect(doc.params).toEqual([expect.objectContaining({ name: 'rate', default: 2.5 })])
  expect(doc.functions).toEqual([expect.objectContaining({ name: 'double', args: 'x', body: 'return 2 * x * self.rate' })])
  expect(doc.populations).toEqual([expect.objectContaining({ name: 'population', agent: 'MyAgent', size: 0 })])
  expect(doc.agents).toEqual([{ name: 'MyAgent', vars: [expect.objectContaining({ name: 'variable', initial: 0 })] }])
  expect(doc.blocks.length).toBe(4) // the flowchart is as it was
})

test('a floor model shows its blocks and its floor on one canvas; the floor opens for editing and comes back', async ({ page }) => {
  copyFileSync(join(repo, 'examples/dogfood/hospital_floor.vz.json'), path('onecanvas.vz.json'))
  const before = readFileSync(path('onecanvas.vz.json'))
  await page.goto('/?file=onecanvas.vz.json')
  await expect(page.locator('.react-flow__node[data-id="triage"]')).toBeVisible()
  const floor = page.locator('.react-flow__node[data-id="#floor"]')
  await expect(floor).toBeVisible()
  await expect(page.getByRole('button', { name: 'Logic', exact: true })).toHaveCount(0)
  await page.locator('.react-flow__controls-fitview').click() // the first view is the flowchart; the floor is beside it
  await floor.dblclick()
  await expect(page.getByRole('toolbar', { name: 'Floor tools' })).toBeVisible()
  await page.getByRole('button', { name: 'Back to the canvas' }).click()
  await expect(page.locator('.react-flow__node[data-id="triage"]')).toBeVisible()
  await expect(page.locator('.state')).toHaveText('saved') // looking moved nothing
  expect(readFileSync(path('onecanvas.vz.json')).equals(before)).toBe(true)
})

// The acceptance of stage 3: Kanjurmarg built in the editor from nothing, with the shipped file
// only as the list of what to type, then saved, run, and compared with the shipped file.
test('Kanjurmarg built from an empty model in the editor gives the shipped model\'s numbers', async ({ page }) => {
  test.setTimeout(600_000) // the run on the screen takes 25 s alone, minutes on a machine busy with other work
  await page.setViewportSize({ width: 1440, height: 900 })
  const ref = JSON.parse(readFileSync(join(repo, 'examples/dogfood/kanjurmarg.vz.json'), 'utf8'))
  const shots = process.env.VZ_SHOTS // acceptance 6 of charts and data: screenshots, when it names a folder
  const shot = (name: string) => page.screenshot({ path: join(tmpdir(), `vz-stage3-${name}.png`) })
  const lines = (v: string | string[]) => (Array.isArray(v) ? v.join('\n') : v)
  const value = (v: unknown) => (typeof v === 'string' ? v : JSON.stringify(v))
  const advanced = async () => {
    if (!(await field(page, 'traced').isVisible())) await page.locator('.panel summary', { hasText: 'Advanced' }).click()
  }
  await page.goto('/?file=kanjurmarg_built.vz.json') // not there yet: opens empty
  await expect(page.locator('.empty-card')).toBeVisible()

  // Main's settings and the code block (constants and helpers)
  await type(page, 'model name', ref.name)
  await type(page, 'seed', String(ref.seed))
  await type(page, 'until', String(ref.run.until))
  await type(page, 'replications', String(ref.run.replications))
  await type(page, 'code', lines(ref.code))

  // Main's elements, in the file's order (the order of vars and events is the order of rows and draws)
  for (const p of ref.params) {
    await chip(page, 'Parameter').click()
    await type(page, 'name', p.name)
    await type(page, 'default', value(p.default))
  }
  for (const v of ref.vars) {
    await chip(page, 'Variable').click()
    await type(page, 'name', v.name)
    await type(page, 'initial', value(v.initial))
    if (v.traced === false) { await advanced(); await field(page, 'traced').uncheck() }
  }
  for (const f of ref.functions) {
    await chip(page, 'Function').click()
    await type(page, 'name', f.name)
    if (f.args) await type(page, 'arguments', f.args)
    await type(page, 'body', lines(f.body))
  }
  for (const e of ref.events) {
    await chip(page, 'Event').click()
    await type(page, 'name', e.name)
    await field(page, 'trigger').selectOption(e.trigger)
    for (const key of ['at', 'first', 'every', 'rate']) {
      if (!(key in e)) continue
      if (typeof e[key] === 'object') await field(page, `${key} is Python`).check()
      await type(page, key, value(typeof e[key] === 'object' ? e[key].code : e[key]))
    }
    await type(page, 'action', lines(e.action))
  }
  // Main's data elements, from the palette's Analysis section (charts and data, stage 3)
  for (const d of ref.data) await addData(page, d)
  if (shots) {
    await page.locator('.dock.left .group.section').filter({ hasText: 'Analysis' }).scrollIntoViewIfNeeded()
    await page.locator('.dock.left').screenshot({ path: join(shots, 'analysis-palette.png') })
  }
  // a population before its agent type exists: the Problems dock says so
  await chip(page, 'Population').click()
  await type(page, 'name', ref.populations[0].name)
  await expect(page.getByRole('tabpanel', { name: 'Problems' })).toContainText(`populations.${ref.populations[0].name}`)
  await shot('problems')

  // the agent type, on its own canvas
  const agent = ref.agents[0]
  await chip(page, 'Agent type').click()
  await type(page, 'name', agent.name)
  for (const key of ['on_startup', 'on_arrival', 'on_destroy']) if (agent[key]) await type(page, key, lines(agent[key]))
  for (const p of agent.params) {
    await chip(page, 'Parameter').click()
    await type(page, 'name', p.name)
    await type(page, 'default', value(p.default))
  }
  for (const v of agent.vars) {
    await chip(page, 'Variable').click()
    await type(page, 'name', v.name)
    await type(page, 'initial', value(v.initial))
    if (v.traced === false) { await advanced(); await field(page, 'traced').uncheck() }
  }
  await page.locator('.react-flow__pane').click({ position: { x: 600, y: 500 } })
  await shot('agent-canvas')

  // back on Main: the population takes the agent type
  await page.getByRole('tab', { name: 'Main' }).click()
  await page.getByRole('tab', { name: 'Model' }).click()
  await page.locator('.tree').getByText(ref.populations[0].name, { exact: true }).click()
  await field(page, 'agent type').selectOption(agent.name)
  await expect(page.getByRole('tabpanel', { name: 'Problems' })).toHaveText('Nothing to fix.')

  // the floor: one point per way-point, from the Space section of the palette
  await page.getByRole('tab', { name: 'Palette' }).click()
  await chip(page, 'Point').click()
  await page.getByRole('button', { name: 'Start a floor' }).click()
  const canvas = page.locator('.floor canvas')
  const box = (await canvas.boundingBox())!
  for (const [i, pl] of ref.space.places.entries()) {
    await page.getByRole('toolbar', { name: 'Floor tools' }).getByRole('button', { name: 'Point', exact: true }).click()
    await page.mouse.click(box.x + 150 + (i % 8) * 60, box.y + 220 + Math.floor(i / 8) * 60) // clear of the tool bar over the top left
    const id = page.locator('.panel .field').filter({ has: page.locator('.field-name', { hasText: /^id$/ }) }).locator('input')
    await id.fill(pl.id)
    await id.press('Enter')
    for (const k of ['x', 'y']) {
      await floorField(page, k).fill(String(pl[k]))
      await floorField(page, k).press('Enter')
    }
  }
  await page.getByRole('toolbar', { name: 'Floor tools' }).getByRole('button', { name: 'Select', exact: true }).click()
  await page.keyboard.press('Escape') // nothing picked: the floor's own settings
  await floorField(page, 'speed \\(units per time unit\\)').fill(String(ref.space.speed))
  await floorField(page, 'speed \\(units per time unit\\)').press('Enter')
  await page.getByRole('button', { name: 'Back to the canvas' }).click()
  // the two charts, on Main's canvas, each series picked from what the model has
  for (const c of ref.charts) await addChart(page, c)
  if (shots) await page.screenshot({ path: join(shots, 'chart-properties.png') })
  await expect(page.getByRole('tabpanel', { name: 'Problems' })).toHaveText('Nothing to fix.')
  await save(page)
  const built = JSON.parse(readFileSync(path('kanjurmarg_built.vz.json'), 'utf8'))
  expect(built.data.map(unplacedData)).toEqual(ref.data.map(unplacedData))
  expect(built.charts.map(asMeant)).toEqual(ref.charts.map(asMeant))
  await page.reload() // the first view a user gets of the saved model
  await expect(page.locator('.react-flow__node[data-id="events.naval_in"]')).toBeVisible()
  await page.waitForTimeout(500)
  await shot('main-canvas')
  await page.locator('.react-flow__node[data-id="events.naval_in"]').click()
  await expect(head(page)).toHaveText('naval_in - Event')
  await shot('properties')

  // run it on the screen
  answer(page)
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 480_000 })
  // both charts drawn on the Results tab's Dashboard, at the end of the run
  await page.getByRole('button', { name: 'Results', exact: true }).click()
  const plot = page.locator('.dash-chart[data-chart="utilization"]'), hist = page.locator('.dash-chart[data-chart="utilization_histogram"]')
  await expect(plot.locator('canvas')).toBeVisible()
  await expect(plot).toHaveAttribute('data-points', /^\d{2,}$/)
  await expect(hist.locator('svg')).toHaveAttribute('data-marks', '118') // 59 minutes of each FOB
  if (shots) await page.screenshot({ path: join(shots, 'results-dashboard.png') })
  await page.getByRole('button', { name: 'Report', exact: true }).click() // the report, one click away
  const report = page.frameLocator('iframe[title="Results"]')
  await expect(report.locator('#charts [data-chart="utilization_histogram"] .plotly-graph-div')).toBeVisible({ timeout: 120_000 })
  if (shots) await report.locator('#charts').screenshot({ path: join(shots, 'report-charts.png') })
  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  await expect(page.locator('.plot-node[data-preview="run"]')).toHaveCount(2) // the canvas draws the last run
  await page.reload() // the first view: Main's elements, and its charts below them drawing the last run
  await expect(page.locator('.plot-node[data-preview="run"]')).toHaveCount(2)
  await page.waitForTimeout(500)
  if (shots) await page.screenshot({ path: join(shots, 'kanjurmarg-main-canvas.png') })

  // the same numbers as the shipped file for the same seed: every trace row, the data read as JSON
  // (the editor writes 78.0 as 78, as JavaScript reads it), and each var's final value
  expect(existsSync(path('kanjurmarg_built.vz.json'))).toBe(true)
  const out = execFileSync('uv', ['run', 'python', '-c', `
import json, sys
from vz.core.trace import rows
from vz.modelfile import load
from vz.stats import summarize
from vz.core.trace import meta
a, b = (load(p).run(until=60, replications=3).trace for p in sys.argv[1:3])
ra = [(*r[:9], json.loads(r[9]) if r[9] else None) for r in rows(a)]
rb = [(*r[:9], json.loads(r[9]) if r[9] else None) for r in rows(b)]
assert meta(a)["graph"]["data"] == meta(b)["graph"]["data"]
sa, sb = summarize(a), summarize(b)
finals = {k[1]: (sa[k].mean, sb[k].mean) for k in sa if k[0] == "var" and k[2] == "final"}
print(json.dumps({"rows": len(ra), "same": ra == rb, "finals": finals}))
`, path('kanjurmarg_built.vz.json'), join(repo, 'examples/dogfood/kanjurmarg.vz.json')], { cwd: repo, encoding: 'utf8' })
  const got = JSON.parse(out.trim().split('\n').pop()!)
  console.log(`kanjurmarg built in the editor: ${got.rows} rows, same: ${got.same}, fob2 ${got.finals.fob2}`)
  expect(got.same).toBe(true)
  expect(got.rows).toBeGreaterThan(100_000)
  for (const [, [a, b]] of Object.entries(got.finals) as [string, [number, number]][]) expect(a).toBe(b)
})

test('a rename to a name already taken is refused, in the panel and in the tree', async ({ page }) => {
  copyFileSync(path('mm1.vz.json'), path('taken.vz.json'))
  await page.goto('/?file=taken.vz.json')
  await chip(page, 'Variable').click()
  await type(page, 'name', 'x')
  await chip(page, 'Variable').click()
  await type(page, 'name', 'queue') // a block's id: Main's names are shared with blocks and pools
  await expect(page.locator('.panel .field-error')).toHaveText('queue is taken')
  await type(page, 'name', 'x')
  await expect(page.locator('.panel .field-error')).toHaveText('x is taken')
  await chip(page, 'Agent type').click()
  await chip(page, 'Agent type').click()
  await type(page, 'name', 'MyAgent')
  await expect(page.locator('.panel .field-error')).toHaveText('MyAgent is taken')
  await page.getByRole('tab', { name: 'Model' }).click()
  const alerts: string[] = []
  page.on('dialog', (d) => { if (d.type() === 'prompt') void d.accept('x'); else { alerts.push(d.message()); void d.accept() } })
  await page.locator('.tree').getByText('variable', { exact: true }).click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Rename' }).click()
  await expect.poll(() => alerts).toEqual(['x is taken'])
  await save(page)
  expect(read('taken.vz.json').vars.map((v: { name: string }) => v.name)).toEqual(['x', 'variable'])
  expect(read('taken.vz.json').agents.map((a: { name: string }) => a.name)).toEqual(['MyAgent', 'MyAgent_2'])
})

test('on open, Main\'s canvas is at a zoom where an element\'s label can be read', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  copyFileSync(join(repo, 'examples/dogfood/kanjurmarg.vz.json'), path('readable.vz.json'))
  await page.goto('/?file=readable.vz.json')
  const pane = (await page.locator('.react-flow').boundingBox())!
  await expect(page.locator('.react-flow__node-element').first()).toBeVisible()
  await page.waitForTimeout(500) // the first fit, once the nodes are measured
  const labels = await page.locator('.react-flow__node-element .node-id').evaluateAll((els) => els.map((e) => {
    const r = e.getBoundingClientRect()
    return { x: r.x, y: r.y, w: r.width, h: r.height }
  }))
  const inView = labels.filter((r) => r.x >= pane.x && r.y >= pane.y && r.x + r.w <= pane.x + pane.width && r.y + r.h <= pane.y + pane.height)
  expect(inView.length).toBeGreaterThan(3)
  for (const r of inView) expect(r.h).toBeGreaterThanOrEqual(11) // 12 px type at 1 is about 15.6 high; 11 is the floor
})
