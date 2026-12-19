// Experiments in the editor (Phase 9, stage 2): the Model tree's Experiments group, the experiment
// page, a run with progress and cancel, and its results, against the files `vz experiment` runs.
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

const dir = process.env.VZ_E2E_DIR!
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
