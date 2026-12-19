// Adding a model file's data elements and charts in the editor alone, from the palette's Analysis
// section and the panel (charts and data, stage 3), as the build-from-nothing tests do.
import { expect, type Page } from '@playwright/test'

const DATA_LABEL: Record<string, string> = { dataset: 'Data Set', statistics: 'Statistics', histogram: 'Histogram Data', output: 'Output' }
const CHART_LABEL: Record<string, string> = { time_plot: 'Time Plot', time_stack: 'Time Stack Chart', plot: 'Plot', bar: 'Bar Chart',
  stack: 'Stack Chart', pie: 'Pie Chart', histogram: 'Histogram' }
const chip = (page: Page, name: string) => page.locator('.dock.left').getByRole('button', { name, exact: true })
const field = (page: Page, label: string) => page.locator('.panel').getByLabel(label, { exact: true })
const head = (page: Page) => page.locator('.panel .panel-head h3')
async function type(page: Page, label: string, text: string) {
  const f = field(page, label)
  await f.fill(text)
  await f.press('Enter')
}
const show = (v: unknown) => (typeof v === 'object' && v !== null && 'code' in v ? (v as { code: string }).code : JSON.stringify(v))

// One data element of the file, on the canvas showing (Main's, or an agent type's).
export async function addData(page: Page, d: Record<string, any>) {
  await chip(page, DATA_LABEL[d.kind]).click()
  await expect(head(page)).toContainText(`- ${DATA_LABEL[d.kind]}`)
  await type(page, 'name', d.name)
  await expect(head(page)).toHaveText(`${d.name} - ${DATA_LABEL[d.kind]}`)
  for (const k of ['every', 'first', 'keep', 'bins', 'low', 'high']) if (k in d) await type(page, k, String(d[k]))
  if (d.continuous) await field(page, 'continuous').check()
  if ('value' in d) {
    const code = typeof d.value === 'object' && d.value !== null
    if (code !== (await field(page, 'value is Python').isChecked())) await field(page, 'value is Python').setChecked(code)
    await type(page, 'value', show(d.value))
  }
}

// One chart of the file, on Main's canvas: its name, title, each series (source, title, color),
// scale, and legend.
export async function addChart(page: Page, c: Record<string, any>) {
  await chip(page, CHART_LABEL[c.kind]).click()
  await expect(head(page)).toContainText(`- ${CHART_LABEL[c.kind]}`)
  await type(page, 'name', c.name)
  await expect(head(page)).toHaveText(`${c.name} - ${CHART_LABEL[c.kind]}`)
  if (c.title) await type(page, 'title', c.title)
  for (const [i, s] of (c.series as Record<string, any>[]).entries()) {
    if (i > 0 || !(await field(page, 'series 1 source').count())) await page.locator('.panel').getByRole('button', { name: 'add series' }).click()
    await field(page, `series ${i + 1} source`).selectOption(JSON.stringify(s.source))
    if (s.title) await type(page, `series ${i + 1} title`, s.title)
    if (s.color) await type(page, `series ${i + 1} color`, s.color)
  }
  for (const k of ['window', 'y_min', 'y_max']) if (k in c) await type(page, k, String(c[k]))
  if (c.legend === false) await field(page, 'legend').uncheck()
}

// A chart as it means: legend true is the default, which the editor leaves out.
export const asMeant = (c: Record<string, any>) => Object.fromEntries(Object.entries(c).filter(([k, v]) => !(k === 'legend' && v === true)))
