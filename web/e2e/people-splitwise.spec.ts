// Streamlined people and Splitwise, end to end against the dev API with the in-memory Splitwise
// (SPLITWISE_BACKEND=fake: its "sign-in page" comes straight back as if you picked your account).
// Also the screenshot pass for these screens at phone and desktop sizes (../.playwright-mcp/).
import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'
import { expectNoHorizontalOverflow, signIn } from './support'

const shot = (page: Page, name: string, project: string) =>
  page.screenshot({ path: `../.playwright-mcp/ps-${name}-${project}.png`, fullPage: true })

test('one box adds a name, or asks by email carrying the placeholder it probably is', async ({ page }, info) => {
  const tag = randomUUID().replace(/[^a-f]/g, '').slice(0, 5).padEnd(5, 'x')
  const name = `Priya ${tag.charAt(0).toUpperCase()}${tag.slice(1)}`
  await page.goto('/people')
  await page.getByRole('button', { name: 'Add someone', exact: true }).click()
  const dialog = page.getByRole('dialog')
  const box = dialog.getByRole('textbox', { name: 'Name, email or @id' })
  await box.fill(name)
  await dialog.getByRole('button', { name: `Add ${name}`, exact: true }).click()
  await expect(page.getByText(`${name} added`)).toBeVisible()

  // an email whose name is that placeholder: it's offered (and chosen) as "who this is"
  await box.fill(`${name.toLowerCase().replace(' ', '.')}@example.com`)
  const who = dialog.getByRole('group', { name: 'Is this one of your people?' })
  await expect(who.getByRole('radio', { name, exact: true })).toBeChecked()
  await expect(dialog.getByText(`your bills with ${name} are theirs too`)).toBeVisible()
  await expectNoHorizontalOverflow(page)
  await shot(page, 'add-someone', info.project.name)
  await dialog.getByRole('button', { name: 'Send request', exact: true }).click()
  await expect(dialog.getByText('Request sent')).toBeVisible()
  await dialog.getByRole('button', { name: 'Done', exact: true }).click()

  // the placeholder now shows who it's waiting on; one accept on their side would link it
  const row = page.getByRole('list', { name: 'Saved people' }).getByRole('listitem').filter({ hasText: name })
  await expect(row.getByText(/asked/)).toBeVisible()
})

test('account: profile first, a friend link with QR, and Splitwise connected in one step', async ({ page }, info) => {
  await page.goto('/account')
  const main = page.locator('main')
  await expect(main.getByRole('heading', { name: 'Profile' })).toBeVisible()
  await expect(main.getByRole('img', { name: 'QR code of your friend link' })).toBeVisible()
  await expect(main.getByText(/\/f\/[\w-]{20,}/)).toBeVisible()
  // dev accounts are username accounts, so they keep a password row; Google accounts don't
  const apps = main.getByRole('region', { name: 'Connected apps' })
  const connect = apps.getByRole('button', { name: 'Connect', exact: true })
  if (await connect.isVisible()) {
    await connect.click()
    await expect(page).toHaveURL(/\/account$/)
    await expect(page.getByText(/Connected to Splitwise as/)).toBeVisible()
  }
  await expect(apps.getByRole('button', { name: 'Disconnect', exact: true })).toBeVisible()
  await expectNoHorizontalOverflow(page)
  await shot(page, 'account', info.project.name)
})

// Read-only on purpose: other specs need Tomás to stay George's placeholder. Saying yes (and the
// placeholder rules around it) is covered by backend tests/test_people_splitwise.py.
test('friend link: someone opens it signed in and is one tap from being a friend', async ({ page, browser, baseURL }, info) => {
  await page.goto('/account')
  const url = await page.locator('main').getByText(/\/f\/[\w-]{20,}/).innerText()
  const path = new URL(url).pathname
  await page.goto(path)
  await expect(page.getByText('This is your own friend link.', { exact: false })).toBeVisible()

  const ctx = await browser.newContext({ storageState: { cookies: [], origins: [] }, baseURL })
  const tomas = await ctx.newPage()
  try {
    await signIn(tomas, 'tomas')
    await tomas.goto(path)
    await expect(tomas.getByRole('heading', { name: 'Friend link' })).toBeVisible()
    await expect(tomas.getByText('George', { exact: true })).toBeVisible()
    await expect(tomas.getByRole('button', { name: 'Add George', exact: true })).toBeEnabled()
    await expectNoHorizontalOverflow(tomas)
    await shot(tomas, 'friend-link', info.project.name)
  } finally {
    await ctx.close()
  }
})

test('a finished bill goes to Splitwise as exact shares, then Splitwise owns it, and can come back', async ({ page }, info) => {
  const title = `E2E splitwise ${randomUUID().slice(0, 8)}`
  await page.goto('/bills/new?mode=quick')
  await page.getByRole('textbox', { name: 'Total', exact: true }).fill('45')
  await page.getByRole('textbox', { name: 'What was it?', exact: true }).fill(title)
  for (const [find, name] of [['Lena', 'Lena Okafor'], ['Maya', 'Maya Lim']] as const) {
    await page.getByRole('textbox', { name: 'Add or find someone', exact: true }).fill(find)
    await page.getByRole('checkbox', { name, exact: true }).check()
  }
  await page.getByRole('button', { name: 'Split it', exact: true }).click()
  await expect(page).toHaveURL(/\/bills\/[0-9a-f-]{36}$/)

  await page.getByRole('button', { name: 'Add to Splitwise', exact: true }).click()
  const sheet = page.getByRole('dialog', { name: 'Add to Splitwise' })
  // connected in the account spec; if not (spec run alone), connect from here and come back
  const connect = sheet.getByRole('button', { name: 'Connect Splitwise' })
  if (await connect.isVisible().catch(() => false)) {
    await connect.click()
    await expect(page.getByRole('dialog', { name: 'Add to Splitwise' })).toBeVisible()
  }
  await expect(sheet.getByRole('combobox', { name: 'Where in Splitwise' })).toBeVisible()
  // "Maya Lim" is not the demo's "Maya Tan", so nothing is guessed the first time; after one send
  // the choices are remembered and come back filled in
  const mayaPick = sheet.getByRole('combobox', { name: 'Maya Lim on Splitwise' })
  if (!(await mayaPick.inputValue())) await expect(sheet.getByText(/Choose who .*Maya Lim/)).toBeVisible()
  await sheet.getByRole('combobox', { name: 'Maya Lim on Splitwise' }).selectOption({ label: 'Maya Tan' })
  await sheet.getByRole('combobox', { name: 'Lena Okafor on Splitwise' }).selectOption({ label: 'Ben' })
  await expectNoHorizontalOverflow(page)
  await shot(page, 'sheet', info.project.name)
  await sheet.getByRole('button', { name: 'Add to Splitwise', exact: true }).click()

  const main = page.locator('main')
  await expect(main.getByText('In Splitwise', { exact: true })).toBeVisible()
  // Received here is recorded in Splitwise too, and the bill stays in step with it
  const received = main.getByRole('list', { name: 'People' }).getByRole('button', { name: 'Received' }).first()
  await received.click()
  await expect(received).toHaveAttribute('aria-pressed', 'true')
  await expect(main.getByText('Mark people paid here', { exact: false })).toBeVisible()
  await expectNoHorizontalOverflow(page)
  await shot(page, 'in-splitwise', info.project.name)

  // back to even (deleting the Splitwise copy): Paid toggles return
  await main.getByRole('button', { name: 'Track in even', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Track in even', exact: true }).click()
  await expect(main.getByText('In Splitwise', { exact: true })).toHaveCount(0)
  await expect(main.getByRole('list', { name: 'People' }).getByRole('button', { name: 'Received' }).first()).toBeVisible()
})
