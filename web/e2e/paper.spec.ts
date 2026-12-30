import { expect, test, type Page } from '@playwright/test';

test.beforeEach(({ page }) => { page.on('pageerror', (e) => { throw e; }); });
async function enter(page: Page, role: 'Clerk' | 'Viewer') {
  await page.goto('/login');
  await page.getByRole('button', { name: role }).click();
  await page.waitForURL(/tray/);
}

test('a photo goes from the letterbox to the books, and the order is complete', async ({ page }) => {
  await enter(page, 'Clerk');
  await page.getByRole('button', { name: 'harju invoice' }).click();
  await page.locator('.copy', { hasText: 'A40917' }).click({ timeout: 30_000 });
  await expect(page.getByRole('combobox', { name: 'Supplier' })).toHaveValue('Harju Fasteners AS');
  await expect(page.getByRole('spinbutton', { name: 'Total' })).toHaveValue('920');
  await expect(page.getByRole('textbox', { name: 'Goods in row 1' })).toHaveValue('Pan head screw M4x12');
  await page.getByRole('button', { name: 'Put in the books' }).click();
  await expect(page.getByRole('heading', { level: 1 })).not.toHaveText('Harju Fasteners AS');
  await page.getByRole('link', { name: 'Billed and delivered' }).click();
  await expect(page.locator('.orders > li', { hasText: 'PO-1044' })).toContainText('Matches');
  await page.goto('/tray');
  await page.getByRole('button', { name: 'harju invoice' }).click();
  await expect(page.getByText(/This very file is already/)).toBeVisible();
});

test('a click on the page corrects a field, and the reader learns from it', async ({ page }) => {
  await enter(page, 'Clerk');
  await page.locator('.copy', { hasText: 'INV-88140' }).click();
  const number = page.getByRole('textbox', { name: 'Number' });
  await number.focus();
  await page.locator('button.word[aria-label="42567"]').click();
  await expect(number).toHaveValue('42567');
  await page.getByRole('spinbutton', { name: 'Total' }).fill('1');
  await page.getByRole('button', { name: 'Save for later' }).click();
  await expect(page.getByText(/Net and tax give .*, but the total says 1\./)).toBeVisible();
  await page.getByRole('spinbutton', { name: 'Total' }).focus();
  await page.locator('button.word[aria-label="3.854,80"]').click();
  await expect(page.getByRole('spinbutton', { name: 'Total' })).toHaveValue('3854.8');
  await page.getByRole('button', { name: 'Put in the books' }).click();
  await page.waitForURL(/papers|tray/);
  await page.goto('/settings');
  await expect(page.locator('.chips li', { hasText: 'Number' })).toContainText('Customer No.');
});

test('warnings before money is paid', async ({ page }) => {
  await enter(page, 'Clerk');
  await page.locator('.copy', { hasText: 'BL-7731' }).click();
  await expect(page.getByText('Corrugated box 40x30x20 cm got dearer: 38.5 last time, 42 now.')).toBeVisible();
  await page.getByRole('link', { name: 'Compare' }).click();
  await expect(page.locator('.orders > li').first()).toContainText('40 too many');
});

test('a viewer reads and exports, and changes nothing', async ({ page }) => {
  await enter(page, 'Viewer');
  await expect(page.getByRole('heading', { name: 'Put paper in here' })).toHaveCount(0);
  await page.getByRole('searchbox').fill('4926');
  await page.locator('.ledger a').click();
  await expect(page.getByText('Aluminium disc 240 mm')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Take out of the books' })).toHaveCount(0);
  await page.goto('/tray');
  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('link', { name: 'Papers as a table' }).click()]);
  expect(file.suggestedFilename()).toBe('papers.csv');
});

test('every page fits a phone in Bangla', async ({ browser }) => {
  const page = await (await browser.newContext({ viewport: { width: 375, height: 760 }, locale: 'bn-BD' })).newPage();
  const problems: string[] = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()); });
  await page.goto('/login');
  await page.getByRole('button', { name: 'হিসাবকর্মী' }).click();
  await page.waitForURL(/tray/);
  const all = await (await page.request.get('/api/documents')).json() as { id: number; state: string }[];
  for (const path of ['/', '/tray', `/papers/${all.find((d) => d.state === 'check')!.id}`, `/papers/${all.find((d) => d.state === 'done')!.id}`, '/orders', '/score', '/settings']) {
    await page.goto(path);
    await page.waitForLoadState('networkidle');
    await expect(page.locator('main')).toContainText(/[\u0980-\u09ff]/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), path).toBeLessThanOrEqual(0);
  }
  expect(problems).toEqual([]);
});
