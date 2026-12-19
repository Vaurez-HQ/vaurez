// Statecharts in the replay (statecharts, stage 2): Bass replays on a floor, figures change fill as
// people adopt, the stacked chart by state shows, and an agent's drawer shows its states.
import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { addChart, addData, asMeant } from './analysis.ts'

const dir = process.env.VZ_E2E_DIR!
const shots = process.env.VZ_SHOTS // a folder for the two screenshots, when asked for
const answer = (page: Page) => page.once('dialog', (d) => void d.accept())
const POTENTIAL = '#8ab4f8', ADOPTER = '#f28b82'

test('Bass replays: figures change fill as people adopt, the stacked chart shows, the drawer shows states', async ({ page }) => {
  // The shipped Bass has no space, so its people have nothing to stand in; this copy puts 300 of
  // them on a grid. Nothing else changes.
  const doc = JSON.parse(readFileSync(join(import.meta.dirname, '../../examples/dogfood/bass.vz.json'), 'utf8'))
  doc.space = { unit: 'm', width: 20, height: 15, places: [] }
  doc.populations[0].size = 300
  doc.populations[0].init = { at: { code: 'lambda i: (i % 20 + 0.5, i // 20 + 0.5)' } }
  doc.run = { until: 30, replications: 1 }
  writeFileSync(join(dir, 'bass_floor.vz.json'), JSON.stringify(doc))
  await page.setViewportSize({ width: 1400, height: 900 })
  await page.goto('/?file=bass_floor.vz.json')
  answer(page) // the trust question: this model holds Python
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 120_000 })

  const floor = page.locator('.floor canvas')
  const fills = async () => JSON.parse((await floor.getAttribute('data-fills')) || '{}') as Record<string, number>
  await expect.poll(async () => (await fills())[POTENTIAL] ?? 0, { timeout: 30_000 }).toBeGreaterThan(250) // all potential at the start
  const chart = page.locator('.plot[data-chart="people.adoption"]')
  await expect(chart).toBeVisible()
  await expect(chart).toHaveAttribute('data-kind', 'states')
  await expect(chart.locator('.plot-legend')).toContainText('Potential')
  await expect(chart.locator('.plot-legend')).toContainText('Adopter')
  await expect(page.locator('.floor-legend')).toContainText('Adopter')

  await page.getByRole('combobox').first().selectOption('2')
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  // people adopt: Adopter figures appear and grow, Potential ones shrink, and the two add to 300
  await expect.poll(async () => (await fills())[ADOPTER] ?? 0, { timeout: 60_000 }).toBeGreaterThan(100)
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  const f = await fills()
  expect(f[ADOPTER] + (f[POTENTIAL] ?? 0)).toBe(300)
  await expect(chart.locator('h4')).toContainText(`Adopter ${f[ADOPTER]}`)
  if (shots) await page.screenshot({ path: join(shots, 'bass-replay.png') })

  const at = await floor.evaluate((c: HTMLCanvasElement) => JSON.parse(c.dataset.first ?? 'null'))
  const box = (await floor.boundingBox())!
  await page.mouse.click(box.x + at[0], box.y + at[1])
  await expect(page.getByRole('heading', { name: /^Person \d+$/ })).toBeVisible()
  const drawer = page.locator('.drawer')
  await expect(drawer.locator('table.agent-chart[data-chart="adoption"]')).toBeVisible()
  await expect(drawer.locator('table.agent-chart th').nth(1)).toHaveText(/^adoption: (Potential|Adopter)$/)
  await expect(drawer.locator('table.agent-chart tbody tr').first()).toContainText('Potential')
  if (shots) await page.screenshot({ path: join(shots, 'bass-drawer.png') })
})

// The statechart editor (statecharts, stage 3).
const repo = join(import.meta.dirname, '../..')
const chip = (page: Page, name: string) => page.locator('.dock.left').getByRole('button', { name, exact: true })
const field = (page: Page, label: string) => page.locator('.panel').getByLabel(label, { exact: true })
const head = (page: Page) => page.locator('.panel .panel-head h3')
const node = (page: Page, key: string) => page.locator(`.react-flow__node[data-id="${key}"]`)
const problems = (page: Page) => page.getByRole('tabpanel', { name: 'Problems' })
const shot = (page: Page, name: string) => (shots ? page.screenshot({ path: join(shots, `stage3-${name}.png`) }) : Promise.resolve())
async function type(page: Page, label: string, text: string) {
  const f = field(page, label)
  await f.fill(text)
  if (await f.evaluate((el) => el.tagName === 'TEXTAREA')) await f.blur()
  else await f.press('Enter')
}
const floorField = (page: Page, name: string) =>
  page.locator('.panel .field').filter({ has: page.locator('.field-name', { hasText: new RegExp(`^${name}$`) }) }).locator('input').first()
// A transition drawn as a user draws it: from one state's lower handle to another's upper one.
async function connect(page: Page, from: string, to: string) {
  const a = node(page, from), b = node(page, to)
  await a.hover()
  const s = (await a.locator('.react-flow__handle-bottom').boundingBox())!
  await page.mouse.move(s.x + s.width / 2, s.y + s.height / 2)
  await page.mouse.down()
  await b.hover()
  const t = (await b.locator('.react-flow__handle-top').boundingBox())!
  await page.mouse.move(t.x + t.width / 2, t.y + t.height / 2, { steps: 10 })
  await page.mouse.up()
}

// Acceptance item 5: Bass built from an empty model in the editor alone, with the shipped file as
// the list of what to type, saved, run, and its rows compared with the shipped file's.
test('Bass built from an empty model in the editor gives the shipped file\'s rows', async ({ page }) => {
  test.setTimeout(900_000) // the run on the screen is the shipped one, 30 replications of 5000 people: minutes on a busy machine
  await page.setViewportSize({ width: 1440, height: 900 })
  const ref = JSON.parse(readFileSync(join(repo, 'examples/dogfood/bass.vz.json'), 'utf8'))
  const value = (v: unknown) => (typeof v === 'string' ? v : JSON.stringify(v))
  await page.goto('/?file=bass_built.vz.json') // not there yet: opens empty
  await expect(page.locator('.empty-card')).toBeVisible()
  await type(page, 'model name', ref.name)
  await type(page, 'seed', String(ref.seed))
  await type(page, 'until', String(ref.run.until))
  await type(page, 'replications', String(ref.run.replications))
  for (const p of ref.params) {
    await chip(page, 'Parameter').click()
    await type(page, 'name', p.name)
    await type(page, 'default', value(p.default))
  }
  for (const v of ref.vars) {
    await chip(page, 'Variable').click()
    await type(page, 'name', v.name)
    await type(page, 'initial', value(v.initial))
    if (v.traced === false) {
      if (!(await field(page, 'traced').isVisible())) await page.locator('.panel summary', { hasText: 'Advanced' }).click()
      await field(page, 'traced').uncheck()
    }
  }
  for (const d of ref.data) await addData(page, d) // the half adoption Output (charts and data, stage 3)
  await chip(page, 'Function').click()
  await type(page, 'name', ref.functions[0].name)
  await type(page, 'body', ref.functions[0].body)

  // the agent type and its statechart, on its own canvas
  const agent = ref.agents[0], sc = agent.statecharts[0]
  const key = (rest: string) => `agents.${agent.name}.statecharts.${sc.name}${rest}`
  await chip(page, 'Agent type').click()
  await type(page, 'name', agent.name)
  await chip(page, 'Statechart').click()
  await expect(head(page)).toHaveText('statechart - Statechart')
  await type(page, 'name', sc.name)
  const [potential, adopter] = sc.states
  await node(page, key('.states.state')).click()
  await expect(head(page)).toHaveText('state - State')
  await type(page, 'name', potential.name)
  await type(page, 'fill', potential.fill)
  await chip(page, 'State').click()
  await expect(head(page)).toHaveText('state - State')
  await type(page, 'name', adopter.name)
  await type(page, 'fill', adopter.fill)
  await type(page, 'on_enter', adopter.on_enter)
  const [ad, wom, contact] = sc.transitions
  for (const t of [ad, wom]) {
    await connect(page, key(`.states.${t.from}`), key(`.states.${t.to}`))
    await expect(head(page)).toHaveText(/^transition(_2)? - Transition$/)
    await type(page, 'name', t.name)
    await field(page, 'trigger').selectOption(t.trigger)
    const v = t[t.trigger]
    if (typeof v === 'object') await field(page, `${t.trigger} is Python`).check()
    await type(page, t.trigger, typeof v === 'object' ? v.code : value(v))
    if (t.guard) await type(page, 'guard', t.guard.code)
  }
  await node(page, key(`.states.${contact.from}`)).click()
  await chip(page, 'Transition').click() // on a picked state: a loop inside it
  await expect(head(page)).toHaveText('transition - Transition') // the name is free again after the two renames
  await type(page, 'name', contact.name)
  await field(page, 'rate is Python').check()
  await type(page, 'rate', contact.rate.code)
  await type(page, 'action', contact.action)

  // back on Main: the population, its start values (typed as JSON: see the stage 3 notes)
  await page.getByRole('tab', { name: 'Main' }).click()
  await chip(page, 'Population').click()
  const pop = ref.populations[0]
  await type(page, 'name', pop.name)
  await field(page, 'agent type').selectOption(pop.agent)
  await field(page, 'size').fill(String(pop.size))
  await field(page, 'size').press('Enter')
  if (!(await page.locator('.panel input[placeholder^="{\\"speed\\""]').isVisible())) await page.locator('.panel summary', { hasText: 'Advanced' }).click()
  const init = page.locator('.panel input[placeholder^="{\\"speed\\""]')
  await init.fill(JSON.stringify(pop.init))
  await init.press('Enter')

  // the grid floor: a floor with its size and no places
  await chip(page, 'Point').click()
  await page.getByRole('button', { name: 'Start a floor' }).click()
  await page.keyboard.press('Escape')
  for (const k of ['width', 'height']) {
    await floorField(page, k).fill(String(ref.space[k]))
    await floorField(page, k).press('Enter')
  }
  await page.getByRole('button', { name: 'Back to the canvas' }).click()
  for (const c of ref.charts) await addChart(page, c) // the Time Stack Chart of Potential and Adopter
  await expect(problems(page)).toHaveText('Nothing to fix.')
  await page.keyboard.press('ControlOrMeta+s')
  await expect(page.locator('.state')).toHaveText('saved')
  const built = JSON.parse(readFileSync(join(dir, 'bass_built.vz.json'), 'utf8'))
  expect(built.charts.map(asMeant)).toEqual(ref.charts.map(asMeant))
  expect(built.data.map(({ x: _x, y: _y, ...d }: Record<string, any>) => d)).toEqual(ref.data)

  // the screenshots: Person's canvas, a transition's properties, the Model tree
  await page.reload()
  await page.getByRole('tab', { name: agent.name }).click()
  await expect(node(page, key('.states.Adopter'))).toBeVisible()
  await page.waitForTimeout(400)
  await shot(page, 'agent-canvas')
  await page.getByRole('tab', { name: 'Model' }).click()
  await page.locator('.tree').getByText('word_of_mouth', { exact: true }).click()
  await expect(head(page)).toHaveText('word_of_mouth - Transition')
  await expect(page.locator(`[data-testid="rf__edge-${key('.transitions.word_of_mouth')}"]`)).toHaveClass(/selected/)
  await shot(page, 'transition-properties')
  await shot(page, 'model-tree')

  // run it on the screen, then compare its rows with the shipped file's
  page.once('dialog', (d) => void d.accept())
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 720_000 })
  const out = execFileSync('uv', ['run', 'python', '-c', `
import json, sys
from vz.core.trace import rows
from vz.modelfile import load
a, b = (load(p).run(until=40, replications=2).trace for p in sys.argv[1:3])
ra = [(*r[:9], json.loads(r[9]) if r[9] else None) for r in rows(a)]
rb = [(*r[:9], json.loads(r[9]) if r[9] else None) for r in rows(b)]
print(json.dumps({"rows": len(ra), "same": ra == rb}))
`, join(dir, 'bass_built.vz.json'), join(repo, 'examples/dogfood/bass.vz.json')], { cwd: repo, encoding: 'utf8' })
  const got = JSON.parse(out.trim().split('\n').pop()!)
  console.log(`bass built in the editor: ${got.rows} rows, same: ${got.same}`)
  expect(got.same).toBe(true)
  expect(got.rows).toBeGreaterThan(20_000)
})

test('a composite state, a state dropped inside it, a branch, and a problem that selects its transition', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const doc = {
    vz_model: 1, populations: [{ name: 'machines', agent: 'Machine', size: 2 }],
    agents: [{ name: 'Machine', statecharts: [{ name: 'life', initial: 'Idle', x: 60, y: 20, states: [
      { name: 'Idle', x: 60, y: 60, w: 140, h: 50, fill: '#c6e6d8' },
      { name: 'Busy', x: 300, y: 60, w: 360, h: 230, initial: 'Working', fill: '#f5c26b' },
      { name: 'Working', parent: 'Busy', x: 330, y: 110, w: 130, h: 46 },
      { name: 'Check', kind: 'branch', x: 160, y: 330 },
      { name: 'Done', kind: 'final', x: 380, y: 380 }],
    transitions: [
      { name: 'start', from: 'Idle', to: 'Busy', trigger: 'rate', rate: 1 },
      { name: 'stop', from: 'Busy', to: 'Check', trigger: 'timeout', timeout: -1 },
      { name: 'again', from: 'Check', to: 'Idle', condition: { code: 'self.rng.random() < 0.5' } },
      { name: 'end', from: 'Check', to: 'Done', default: true }] }] }],
  }
  writeFileSync(join(dir, 'machine.vz.json'), JSON.stringify(doc, null, 1))
  await page.goto('/?file=machine.vz.json')
  await page.getByRole('tab', { name: 'Machine' }).click()
  const busy = node(page, 'agents.Machine.statecharts.life.states.Busy')
  await expect(busy).toBeVisible()
  // a State dropped inside Busy, right of Working, is its child
  const b = (await busy.boundingBox())!
  await chip(page, 'State').dragTo(page.locator('.react-flow__pane'), { targetPosition: { x: b.x - (await page.locator('.react-flow__pane').boundingBox())!.x + b.width - 90, y: b.y - (await page.locator('.react-flow__pane').boundingBox())!.y + b.height - 50 } })
  await expect(head(page)).toHaveText('state - State')
  await expect(page.locator('.panel .panel-head')).toContainText('inside Busy')
  // the problem (a timeout below zero) selects its transition
  await page.locator('.problem-line', { hasText: 'transitions.stop.timeout' }).click()
  await expect(head(page)).toHaveText('stop - Transition')
  await type(page, 'timeout', '2')
  // what is left is a warning (nothing leads to the new state yet): listed, and Run stays on
  await expect(problems(page)).toHaveText(/^warningagents\.Machine\.statecharts\.life\.states\.state unreachable: no transition leads to it$/)
  await expect(page.getByRole('button', { name: 'Run' })).toBeEnabled()
  const pb = (await page.locator('.react-flow__pane').boundingBox())!
  await page.mouse.click(pb.x + pb.width - 40, pb.y + 40) // the empty canvas: nothing picked
  await page.waitForTimeout(300)
  await shot(page, 'composite-branch')
  await page.keyboard.press('ControlOrMeta+s')
  await expect(page.locator('.state')).toHaveText('saved')
  const saved = JSON.parse(readFileSync(join(dir, 'machine.vz.json'), 'utf8'))
  const st = saved.agents[0].statecharts[0]
  expect(st.states.find((s: any) => s.name === 'state').parent).toBe('Busy')
  expect(st.transitions[1].timeout).toBe(2)
})
