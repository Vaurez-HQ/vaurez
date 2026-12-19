// Statecharts in the replay (statecharts, stage 2): Bass replays on a floor, figures change fill as
// people adopt, the stacked chart by state shows, and an agent's drawer shows its states.
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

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
