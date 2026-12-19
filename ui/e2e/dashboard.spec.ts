// The replay's Dashboard (charts and data, stage 2): Kanjurmarg replays and its Dashboard draws both
// of its charts, more as it plays; Bass's Time Stack Chart draws too. Screenshots, when VZ_SHOTS
// names a folder, are taken mid run.
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

const dir = process.env.VZ_E2E_DIR!
const shots = process.env.VZ_SHOTS
const dog = (f: string) => join(import.meta.dirname, '../../examples/dogfood', f)
const clock = async (page: Page) => +((await page.locator('.clock').textContent())!.match(/t = ([\d.]+)/)![1])

async function replay(page: Page, file: string, reps: number) {
  const doc = JSON.parse(readFileSync(dog(file), 'utf8'))
  doc.run.replications = reps // the first replication's rows are the same whatever the count
  writeFileSync(join(dir, `dash_${file}`), JSON.stringify(doc))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/?file=dash_${file}`)
  page.once('dialog', (d) => void d.accept()) // the trust question: the model holds Python
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 300_000 })
  await page.locator('.view-switch').getByRole('button', { name: 'Dashboard' }).click()
  return doc
}

test('Kanjurmarg replays and its Dashboard draws the Time Plot and the Histogram as it plays', async ({ page }) => {
  test.setTimeout(400_000)
  const doc = await replay(page, 'kanjurmarg.vz.json', 1)
  const plot = page.locator('.dash-chart[data-chart="utilization"]')
  const hist = page.locator('.dash-chart[data-chart="utilization_histogram"]')
  await expect(plot).toHaveAttribute('data-kind', 'time_plot')
  await expect(hist).toHaveAttribute('data-kind', 'histogram')
  await expect(plot.locator('h4')).toHaveText(doc.charts[0].title)
  await expect(hist.locator('.plot-legend')).toContainText('FOB 3')
  // where the modeller put them: side by side
  const [a, b] = [(await plot.boundingBox())!, (await hist.boundingBox())!]
  expect(Math.round(b.x - a.x)).toBe(500)
  expect(Math.round(a.width)).toBe(480)

  await page.locator('.transport select').first().selectOption('2')
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  const marks = async () => +((await hist.locator('svg').getAttribute('data-marks')) ?? 0)
  await expect.poll(marks, { timeout: 120_000 }).toBeGreaterThan(8) // 2 bars' worth of minutes at least
  const points = +((await plot.getAttribute('data-points')) ?? 0)
  const first = await marks()
  await expect.poll(marks, { timeout: 120_000 }).toBeGreaterThan(first) // still drawing
  expect(+((await plot.getAttribute('data-points')) ?? 0)).toBeGreaterThan(points)
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  const t = await clock(page)
  expect(t).toBeGreaterThan(5)
  expect(t).toBeLessThan(60) // mid run
  // the histogram holds one value per FOB a minute so far: minutes 1 to floor(t)
  expect(await marks()).toBe(2 * Math.min(59, Math.floor(t)))
  await expect(plot.locator('canvas')).toBeVisible()
  // a bar can be read: 10 bins, so a label at each of the 11 edges, and round ticks up the y axis
  await expect(hist.locator('.xtick')).toHaveCount(11)
  expect(await hist.locator('.ytick').count()).toBeGreaterThanOrEqual(3)
  if (shots) await page.screenshot({ path: join(shots, 'kanjurmarg-dashboard.png') })
})

test('Bass\'s Dashboard draws its Time Stack Chart of Potential and Adopter', async ({ page }) => {
  test.setTimeout(400_000)
  await replay(page, 'bass.vz.json', 1)
  const stack = page.locator('.dash-chart[data-chart="adoption"]')
  await expect(stack).toHaveAttribute('data-kind', 'time_stack')
  await expect(stack.locator('.plot-legend')).toContainText('Potential')
  await expect(stack.locator('.plot-legend')).toContainText('Adopter')
  await page.locator('.transport select').first().selectOption('2')
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect.poll(async () => clock(page), { timeout: 120_000 }).toBeGreaterThan(6)
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  expect(+((await stack.getAttribute('data-points')) ?? 0)).toBeGreaterThan(40)
  if (shots) await page.screenshot({ path: join(shots, 'bass-dashboard.png') })
})

test('renaming a var a chart reads: the chart follows, no problem shows, and it still draws after a run', async ({ page }) => {
  test.setTimeout(300_000)
  const file = 'dash_rename.vz.json'
  writeFileSync(join(dir, file), JSON.stringify({
    vz_model: 1, seed: 1, run: { until: 20, replications: 1 },
    vars: [{ name: 'n', initial: 0 }],
    events: [{ name: 'tick', trigger: 'cyclic', every: 1, action: 'self.n += 1' }],
    charts: [{ name: 'c', kind: 'time_plot', series: [{ source: ['var', 'n'] }] }],
  }))
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/?file=${file}`)
  await page.getByRole('tab', { name: 'Model' }).click()
  await page.locator('.tree').getByText('n', { exact: true }).click()
  const name = page.locator('.panel').getByLabel('name', { exact: true })
  await name.fill('count')
  await name.press('Enter')
  await expect(page.getByRole('tabpanel', { name: 'Problems' })).toHaveText('Nothing to fix.') // the chart follows the rename
  // a rename leaves code as it was (the editor says so), so the event's action is changed by hand
  await page.locator('.tree').getByText('tick', { exact: true }).click()
  const action = page.locator('.panel').getByLabel('action', { exact: true })
  await action.fill('self.count += 1')
  await action.blur()
  await page.keyboard.press('ControlOrMeta+s')
  await expect(page.locator('.state')).toHaveText('saved')
  expect(JSON.parse(readFileSync(join(dir, file), 'utf8')).charts[0].series[0].source).toEqual(['var', 'count'])
  await page.reload() // the problems come with the file as it opens: none
  await expect(page.getByRole('tabpanel', { name: 'Problems' })).toHaveText('Nothing to fix.')
  page.once('dialog', (d) => void d.accept())
  await page.getByRole('button', { name: 'Run' }).click()
  await expect(page.getByRole('button', { name: 'Replay' })).toHaveClass('on', { timeout: 120_000 })
  await page.getByRole('button', { name: 'Results', exact: true }).click()
  const chart = page.locator('.dash-chart[data-chart="c"]')
  await expect(chart.locator('canvas')).toBeVisible()
  await expect(chart).toHaveAttribute('data-points', /^\d{2,}$/)
})
