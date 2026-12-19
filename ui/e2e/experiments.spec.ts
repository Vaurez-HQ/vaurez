// Experiments in the editor (Phase 9, stage 2): the Model tree's Experiments group, the experiment
// page, a run with progress and cancel, and its results, against the files `vz experiment` runs.
import { copyFileSync, existsSync, mkdtempSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

const dir = process.env.VZ_E2E_DIR!
const repo = join(import.meta.dirname, '../..')
const shots = process.env.VZ_SHOTS // a folder for the four screenshots, when asked for
const dog = (name: string) => join(import.meta.dirname, '../../examples/dogfood', name)
// Answer the next dialog (a prompt with `text`, or a confirm) yes.
const answer = (page: Page, text?: string) => page.once('dialog', (d) => void d.accept(text))
const tree = (page: Page) => page.getByRole('tree', { name: 'Model' })

async function openModel(page: Page, file: string) {
  await page.setViewportSize({ width: 1500, height: 950 })
  await page.goto(`/?file=${file}`)
  await page.getByRole('tab', { name: 'Model' }).click()
}

test('the Experiments group: new by mode, rename, duplicate, and delete, each on disk', async ({ page }) => {
  await openModel(page, 'mm1.vz.json')
  const group = tree(page).locator('.group-row', { hasText: 'Experiments' })
  await expect(group).toBeVisible()
  answer(page, 'servers')
  await group.click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'New Parameter Variation' }).click()
  await expect(page.getByRole('tab', { name: 'servers' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByLabel('Experiment servers')).toBeVisible()
  const made = JSON.parse(readFileSync(join(dir, 'servers.vzexp.json'), 'utf8'))
  expect(made).toMatchObject({ vz_experiment: 1, model: 'mm1.vz.json', mode: 'variation', grid: {} })

  const row = tree(page).getByRole('treeitem', { name: 'servers' })
  answer(page, 'two_servers')
  await row.click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Rename' }).click()
  await expect(page.getByRole('tab', { name: 'two_servers' })).toBeVisible()
  expect(existsSync(join(dir, 'servers.vzexp.json'))).toBe(false)
  expect(JSON.parse(readFileSync(join(dir, 'two_servers.vzexp.json'), 'utf8'))).toEqual(made)

  await tree(page).getByRole('treeitem', { name: 'two_servers' }).click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Duplicate' }).click()
  await expect(page.getByRole('tab', { name: 'two_servers_copy' })).toHaveAttribute('aria-selected', 'true')
  expect(readFileSync(join(dir, 'two_servers_copy.vzexp.json'), 'utf8')).toBe(readFileSync(join(dir, 'two_servers.vzexp.json'), 'utf8'))

  for (const name of ['two_servers_copy', 'two_servers']) {
    page.once('dialog', (d) => { expect(d.message()).toContain(`${name}.vzexp.json`); void d.accept() })
    await tree(page).getByRole('treeitem', { name }).click({ button: 'right' })
    await page.getByRole('menuitem', { name: 'Delete' }).click()
    await expect(tree(page).getByRole('treeitem', { name })).toHaveCount(0)
    expect(existsSync(join(dir, `${name}.vzexp.json`))).toBe(false)
  }
  await expect(page.getByRole('tab', { name: 'Main' })).toHaveAttribute('aria-selected', 'true')
})

// The page has saved what is on the screen (or had nothing to save).
const saved = (page: Page) => expect(page.locator('[data-save]')).toHaveAttribute('data-save', 'saved', { timeout: 15_000 })
async function openExp(page: Page, name: string) {
  await tree(page).getByRole('treeitem', { name, exact: true }).click()
  await expect(page.getByLabel(`Experiment ${name}`)).toBeVisible()
}

test('Kanjurmarg scenarios built from nothing on the page is the shipped recipe', async ({ page }) => {
  copyFileSync(dog('kanjurmarg.vz.json'), join(dir, 'kanjurmarg.vz.json'))
  await openModel(page, 'kanjurmarg.vz.json')
  answer(page, 'kanjurmarg_scenarios')
  await tree(page).locator('.group-row', { hasText: 'Experiments' }).click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'New Parameter Variation' }).click()
  const exp = page.getByLabel('Experiment kanjurmarg_scenarios')
  await exp.getByLabel('until').fill('60')
  await exp.getByLabel('seed').fill('1001')
  await exp.getByLabel('replications').fill('30')
  await exp.getByLabel('input to add').selectOption({ label: 'multiplier: param multiplier = 1' })
  await exp.getByRole('button', { name: 'Add input' }).click()
  await exp.getByRole('button', { name: 'range of multiplier' }).click()
  await exp.getByLabel('from of multiplier').fill('1')
  await exp.getByLabel('to of multiplier').fill('1.2')
  await exp.getByLabel('step of multiplier').fill('0.1')
  await exp.getByRole('button', { name: 'Set range' }).click()
  await expect(exp.getByLabel('values of multiplier')).toHaveValue('1, 1.1, 1.2')
  await expect(exp.locator('[data-cases]')).toContainText('3 cases, 30 replications each')
  for (const [name, id] of [['fob2_crossings', 'fob2'], ['fob3_crossings', 'fob3'], ['direct_pf1', 'direct_pf1'], ['fob2_mean_util', 'fob2_mean_util'], ['fob3_mean_util', 'fob3_mean_util']]) {
    await exp.getByLabel('scope').selectOption('var')
    await exp.getByLabel('item').selectOption(id)
    await exp.getByLabel('metric', { exact: true }).selectOption('final')
    await exp.getByLabel('new metric name').fill(name)
    await exp.getByRole('button', { name: 'Add metric' }).click()
  }
  await saved(page)
  const file = JSON.parse(readFileSync(join(dir, 'kanjurmarg_scenarios.vzexp.json'), 'utf8'))
  expect(file).toEqual(JSON.parse(readFileSync(dog('kanjurmarg_scenarios.vzexp.json'), 'utf8')))
  await expect(page.locator('.problem-line[data-experiment]')).toHaveCount(0)
  if (shots) await page.screenshot({ path: join(shots, 'kanjurmarg-setup.png') })

  // run on the screen: every summary number is the command line's on the shipped recipe, to the last digit
  test.setTimeout(900_000)
  page.on('dialog', (d) => void d.accept()) // the trust question, if the model holds Python
  await exp.getByRole('button', { name: 'Run experiment' }).click()
  await expect(exp.locator('[data-run="running"]')).toHaveText(/^(starting|case \d of 3, replication \d+ of 30)$/, { timeout: 60_000 })
  await expect(exp.locator('[data-run="done"]')).toBeVisible({ timeout: 600_000 })
  const out = cli(dog('kanjurmarg_scenarios.vzexp.json'))
  expect(await screenStats(page)).toEqual(csvStats(out))
  const chart = exp.locator('.exp-chart[data-chart="fob2_crossings"]')
  await expect(chart).toHaveAttribute('data-kind', 'line')
  await expect(chart).toHaveAttribute('data-x', '1,1.1,1.2')
  await expect(chart).toHaveAttribute('data-ticks', '1,1.1,1.2') // the x axis ticks at the tested values only
  if (shots) {
    await exp.locator('.exp-downloads').evaluate((e) => e.scrollIntoView({ block: 'start' }))
    await page.screenshot({ path: join(shots, 'variation-result.png') })
  }
})

test('a shipped recipe opened with no edit is not written', async ({ page }) => {
  copyFileSync(dog('kanjurmarg.vz.json'), join(dir, 'kanjurmarg.vz.json'))
  copyFileSync(dog('kanjurmarg_scenarios.vzexp.json'), join(dir, 'shipped_scenarios.vzexp.json'))
  const before = statSync(join(dir, 'shipped_scenarios.vzexp.json')).mtimeMs
  await openModel(page, 'kanjurmarg.vz.json')
  await openExp(page, 'shipped_scenarios')
  const exp = page.getByLabel('Experiment shipped_scenarios')
  await expect(exp.locator('tr[data-input="multiplier"]')).toContainText('param multiplier')
  await expect(exp.getByLabel('values of multiplier')).toHaveValue('1, 1.1, 1.2')
  await expect(exp.locator('tr[data-metric]')).toHaveCount(5)
  // every box on the page has the editor's field look, the metric names and the range boxes too
  await exp.getByRole('button', { name: 'range of multiplier' }).click()
  const looks = await exp.locator('input').evaluateAll((els) => els.map((e) => {
    const c = getComputedStyle(e)
    return `${e.getAttribute('aria-label')}: ${c.paddingLeft} ${c.minHeight}`
  }))
  expect(looks.length).toBeGreaterThan(10)
  for (const l of looks) expect(l).toMatch(/: 8px 28px$/)
  await page.waitForTimeout(1500) // longer than the save's wait after an edit
  await saved(page)
  expect(statSync(join(dir, 'shipped_scenarios.vzexp.json')).mtimeMs).toBe(before)
  expect(readFileSync(join(dir, 'shipped_scenarios.vzexp.json'), 'utf8')).toBe(readFileSync(dog('kanjurmarg_scenarios.vzexp.json'), 'utf8'))
})

const HOSPITAL = ['hospital_floor_variation', 'hospital_floor_monte_carlo', 'hospital_floor_monte_carlo_sampled', 'hospital_floor_sensitivity']

test('the hospital recipes open from the pick lists and save back byte for byte', async ({ page }) => {
  copyFileSync(dog('hospital_floor.vz.json'), join(dir, 'hospital_floor.vz.json'))
  for (const n of HOSPITAL) copyFileSync(dog(`${n}.vzexp.json`), join(dir, `${n}.vzexp.json`))
  await openModel(page, 'hospital_floor.vz.json')
  for (const n of HOSPITAL) {
    const shipped = readFileSync(dog(`${n}.vzexp.json`), 'utf8')
    const recipe = JSON.parse(shipped)
    await openExp(page, n)
    const exp = page.getByLabel(`Experiment ${n}`)
    // every input binds what the lists offer (shown by its label, with the model's value), every metric is listed
    for (const input of Object.keys(recipe.inputs ?? {})) await expect(exp.locator(`tr[data-input="${input}"] td.mono.small`)).not.toContainText('{')
    if (recipe.inputs?.night_doctors) await expect(exp.locator('tr[data-input="night_doctors"]')).toContainText('pool doctors schedule[0][1]')
    for (const metric of Object.keys(recipe.metrics)) await expect(exp.locator(`tr[data-metric="${metric}"]`)).toBeVisible()
    await expect(page.locator('.problem-line[data-experiment]')).toHaveCount(0)
    // an edit and its undoing: the file goes through the page's save twice and is the shipped text again
    await exp.getByLabel('seed').fill('203')
    await saved(page)
    expect(JSON.parse(readFileSync(join(dir, `${n}.vzexp.json`), 'utf8')).seed).toBe(203)
    await exp.getByLabel('seed').fill('202')
    await saved(page)
    expect(readFileSync(join(dir, `${n}.vzexp.json`), 'utf8')).toBe(shipped)
  }
})

test('a wrong recipe shows its problem in the bottom dock', async ({ page }) => {
  const bad = { vz_experiment: 1, model: 'mm1.vz.json', mode: 'variation', until: 100, seed: 1, replications: 2,
    inputs: { servers: { kind: 'block', id: 'server', path: ['capacity'] } }, metrics: { done: ['system', '', 'destroyed'] }, grid: { servers: [] } }
  writeFileSync(join(dir, 'wrong.vzexp.json'), JSON.stringify(bad))
  await openModel(page, 'mm1.vz.json')
  await openExp(page, 'wrong')
  await expect(page.locator('.problem-line[data-experiment="wrong"]')).toContainText('grid.servers must be a non-empty list of values')
  await page.getByRole('button', { name: 'Run experiment' }).click()
  await expect(page.locator('[data-refused]')).toHaveText('Run refused: grid.servers: must be a non-empty list of values')
  expect(existsSync(join(dir, 'wrong.vzexp'))).toBe(false)
})

test('Cancel stops a run within a few seconds and keeps the last result', async ({ page }) => {
  const quick = { vz_experiment: 1, model: 'mm1.vz.json', mode: 'variation', until: 200, seed: 3, replications: 2,
    inputs: { servers: { kind: 'block', id: 'server', path: ['capacity'] } }, metrics: { done: ['system', '', 'destroyed'] }, grid: { servers: [1, 2] } }
  writeFileSync(join(dir, 'cancel_me.vzexp.json'), JSON.stringify(quick))
  await openModel(page, 'mm1.vz.json')
  await openExp(page, 'cancel_me')
  const exp = page.getByLabel('Experiment cancel_me')
  await page.getByRole('button', { name: 'Run experiment' }).click()
  await expect(exp.locator('[data-run="done"]')).toBeVisible({ timeout: 60_000 })
  const before = readFileSync(join(dir, 'cancel_me.vzexp/results.json'))
  await exp.getByLabel('until').fill('500000')
  await exp.getByLabel('replications').fill('50')
  await page.getByRole('button', { name: 'Run experiment' }).click()
  await expect(exp.locator('[data-run="running"]')).toHaveText(/^case [12] of 2, replication \d+ of 50$/, { timeout: 60_000 })
  const t = Date.now()
  await exp.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(exp.locator('[data-run="cancelled"]')).toBeVisible({ timeout: 5_000 })
  expect(Date.now() - t).toBeLessThan(5_000)
  expect(readFileSync(join(dir, 'cancel_me.vzexp/results.json')).equals(before)).toBe(true)
  await expect.poll(() => readdirSync(dir).filter((f) => f.startsWith('.vz-experiment-')), { timeout: 10_000 }).toEqual([])
})

// `vz experiment RECIPE --out` on a recipe file: the command line's own result files.
function cli(recipe: string): string {
  const out = join(mkdtempSync(join(tmpdir(), 'vz-cli-')), 'out')
  execFileSync('uv', ['run', 'vz', 'experiment', recipe, '--out', out], { cwd: repo, stdio: 'pipe' })
  return out
}
const STATS = ['mean', 'half', 'lo', 'hi'] as const
const num = (v: string | null | undefined) => (v ? Number(v) : null) // a number to the last digit: 280.0 and 280 are one
// The summary table on the screen, as numbers: per case and metric, its mean (or every stat).
async function screenStats(page: Page, stats: readonly string[] = STATS) {
  const rows = await page.locator('table[aria-label="summary"] tbody tr').evaluateAll((trs, ks) => trs.map((r) => [
    r.getAttribute('data-case'), r.getAttribute('data-metric'),
    ...ks.map((k) => r.querySelector(`[data-stat="${k}"]`)!.getAttribute('data-value'))]), stats as string[])
  return rows.map(([c, m, ...v]) => [c, m, ...v.map(num)])
}
const screenMeans = (page: Page) => screenStats(page, ['mean'])
// summary.csv's rows as the same lists.
function csvStats(out: string, stats: readonly string[] = STATS) {
  const [head, ...rows] = readFileSync(join(out, 'summary.csv'), 'utf8').trim().split(/\r?\n/)
  const cols = head.split(',')
  return rows.map((line) => {
    const cells = line.match(/("([^"]|"")*"|[^,]*)(,|$)/g)!.map((c) => c.replace(/,$/, ''))
    return [cells[cols.indexOf('case')], cells[cols.indexOf('metric')], ...stats.map((k) => num(cells[cols.indexOf(k)]))]
  })
}
const csvMeans = (out: string) => csvStats(out, ['mean'])

const REDUCED: Record<string, { from: string; over: Record<string, unknown>; kind: string }> = {
  small_variation: { from: 'hospital_floor_variation', over: { grid: { night_doctors: [3, 4] } }, kind: 'line' },
  small_monte_carlo: { from: 'hospital_floor_monte_carlo', over: { replications: 4 }, kind: 'histogram' },
  small_sensitivity: { from: 'hospital_floor_sensitivity', over: { axes: { night_doctors: [3, 4], beds: [6, 8] } }, kind: 'tornado' },
}

test('one hospital recipe of each mode runs on screen, reduced, as the command line runs the same copy', async ({ page }) => {
  test.setTimeout(600_000)
  page.on('dialog', (d) => void d.accept()) // the trust question: the hospital holds Python
  copyFileSync(dog('hospital_floor.vz.json'), join(dir, 'hospital_floor.vz.json'))
  for (const [n, r] of Object.entries(REDUCED)) {
    const recipe = { ...JSON.parse(readFileSync(dog(`${r.from}.vzexp.json`), 'utf8')), until: 4320, warmup: 1440, replications: 2, ...r.over }
    writeFileSync(join(dir, `${n}.vzexp.json`), JSON.stringify(recipe, null, 1))
  }
  await openModel(page, 'hospital_floor.vz.json')
  for (const [n, r] of Object.entries(REDUCED)) {
    await openExp(page, n)
    const exp = page.getByLabel(`Experiment ${n}`)
    await exp.getByRole('button', { name: 'Run experiment' }).click()
    await expect(exp.locator('[data-run="done"]')).toBeVisible({ timeout: 240_000 })
    await expect(exp.locator('.exp-chart').first()).toHaveAttribute('data-kind', r.kind)
    await expect(exp.locator('.exp-chart canvas').first()).toBeVisible()
    const out = cli(join(dir, `${n}.vzexp.json`))
    for (const f of ['summary.csv', 'replications.csv']) expect(readFileSync(join(dir, `${n}.vzexp`, f)).equals(readFileSync(join(out, f)))).toBe(true)
    expect(await screenMeans(page)).toEqual(csvMeans(out))
    if (r.kind === 'tornado') await expect(exp.locator('.exp-chart').first()).toHaveAttribute('data-order', /night_doctors|beds/)
    if (r.kind === 'histogram') await expect(exp.locator('.exp-chart').first()).toHaveAttribute('data-p95', /\d/)
    if (shots && r.kind !== 'line') {
      await exp.locator('.exp-chart').first().scrollIntoViewIfNeeded()
      await page.screenshot({ path: join(shots, r.kind === 'histogram' ? 'monte-carlo-histogram.png' : 'sensitivity-tornado.png') })
    }
    // an edit after the run: the result says the setup changed
    await exp.getByLabel('seed').fill('9')
    await expect(exp.locator('[data-stale]')).toContainText('Setup changed since this result', { timeout: 15_000 })
    await exp.getByLabel('seed').fill(String(JSON.parse(readFileSync(dog(`${r.from}.vzexp.json`), 'utf8')).seed))
    await expect(exp.locator('[data-stale]')).toHaveCount(0, { timeout: 15_000 })
  }
})

test('an edit made just before leaving the page is saved, under the name it was made in', async ({ page }) => {
  const r = { vz_experiment: 1, model: 'mm1.vz.json', mode: 'variation', until: 200, seed: 3, replications: 2,
    inputs: { servers: { kind: 'block', id: 'server', path: ['capacity'] } }, metrics: { done: ['system', '', 'destroyed'] }, grid: { servers: [1, 2] } }
  writeFileSync(join(dir, 'leave_me.vzexp.json'), JSON.stringify(r))
  await openModel(page, 'mm1.vz.json')
  await openExp(page, 'leave_me')
  const exp = page.getByLabel('Experiment leave_me')
  // a list typed, then straight to Main: the click blurs the box (the edit) and closes the page
  await exp.getByLabel('values of servers').fill('1, 2, 3')
  await page.getByRole('tab', { name: 'Main' }).click()
  await expect.poll(() => JSON.parse(readFileSync(join(dir, 'leave_me.vzexp.json'), 'utf8')).grid.servers).toEqual([1, 2, 3])
  await openExp(page, 'leave_me') // and reopened, the page shows it
  await expect(page.getByLabel('Experiment leave_me').getByLabel('values of servers')).toHaveValue('1, 2, 3')
  // a number typed, then the tab's x at once
  await page.getByLabel('Experiment leave_me').getByLabel('seed').fill('77')
  await page.getByRole('button', { name: 'close leave_me' }).click()
  await expect.poll(() => JSON.parse(readFileSync(join(dir, 'leave_me.vzexp.json'), 'utf8')).seed).toBe(77)
  // a number typed, then a rename from the tree: the edit goes into the file before it moves, and the old name stays gone
  await openExp(page, 'leave_me')
  await page.getByLabel('Experiment leave_me').getByLabel('seed').fill('78')
  answer(page, 'left')
  await tree(page).getByRole('treeitem', { name: 'leave_me', exact: true }).click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Rename' }).click()
  await expect(page.getByLabel('Experiment left')).toBeVisible()
  await expect.poll(() => JSON.parse(readFileSync(join(dir, 'left.vzexp.json'), 'utf8')).seed).toBe(78)
  await page.waitForTimeout(1000) // past the save's wait: nothing comes back under the old name
  expect(existsSync(join(dir, 'leave_me.vzexp.json'))).toBe(false)
})

test('Run after a failed save saves again, and refuses while the file does not hold the screen', async ({ page }) => {
  const r = { vz_experiment: 1, model: 'mm1.vz.json', mode: 'variation', until: 200, seed: 3, replications: 2,
    inputs: { servers: { kind: 'block', id: 'server', path: ['capacity'] } }, metrics: { done: ['system', '', 'destroyed'] }, grid: { servers: [1, 2] } }
  writeFileSync(join(dir, 'unsaved.vzexp.json'), JSON.stringify(r))
  await openModel(page, 'mm1.vz.json')
  await openExp(page, 'unsaved')
  const exp = page.getByLabel('Experiment unsaved')
  const refuse = (route: import('@playwright/test').Route) => route.request().method() === 'PUT'
    ? route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail": "the disk said no"}' }) : route.fallback()
  await page.route('**/api/experiment?*', refuse)
  await exp.getByLabel('seed').fill('41')
  await expect(exp.locator('[data-save]')).toHaveAttribute('data-save', 'not saved: the disk said no')
  await exp.getByRole('button', { name: 'Run experiment' }).click()
  await expect(exp.locator('[data-refused]')).toHaveText('Run refused: not saved: the disk said no')
  await expect(exp.locator('[data-run]')).toHaveCount(0) // no run of the older file
  await page.unroute('**/api/experiment?*', refuse)
  await exp.getByRole('button', { name: 'Run experiment' }).click() // saves again, then runs what the screen shows
  await expect(exp.locator('[data-run="done"]')).toBeVisible({ timeout: 60_000 })
  expect(JSON.parse(readFileSync(join(dir, 'unsaved.vzexp.json'), 'utf8')).seed).toBe(41)
  expect(JSON.parse(readFileSync(join(dir, 'unsaved.vzexp/results.json'), 'utf8')).seed).toBe('41')
})
