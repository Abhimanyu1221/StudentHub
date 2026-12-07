// End-to-end checks against a real backend + built frontend.
// Start the server first (see e2e/README.md) or set E2E_BASE_URL.
import { test, expect } from '@playwright/test';

const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAE0lEQVR4nGOUi+phgAEmOAsvBwAzXgEMLIrktAAAAABJRU5ErkJggg==',
  'base64',
);

function watchBrowser(page) {
  const errors = [];
  const unauthorized = [];
  page.on('pageerror', (error) => errors.push(`pageerror: ${error.message}`));
  page.on('console', (message) => {
    // Browsers log every failed network request. An anonymous session probe is
    // expected to return 401; assert below that it is the only 401.
    if (message.type() === 'error' && !message.text().includes('status of 401')) {
      errors.push(`console: ${message.text()}`);
    }
  });
  page.on('response', (response) => {
    if (response.status() >= 500) errors.push(`http ${response.status()} ${response.url()}`);
    if (response.status() === 401) unauthorized.push(new URL(response.url()).pathname);
  });
  return {
    assertClean() {
      expect(errors).toEqual([]);
      expect(unauthorized.filter((path) => path !== '/api/auth/me')).toEqual([]);
    },
  };
}

async function signInStudent(page) {
  await page.goto('/student/login');
  await page.getByLabel('Username').fill('demo_student');
  await page.getByLabel('Password').fill('DemoStudent123!');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/campus\/account/);
  await expect(page.getByRole('heading', { name: 'My campus account' })).toBeVisible();
}

async function signInAdmin(page) {
  await page.goto('/admin/login');
  await page.getByPlaceholder('Username (admin)').fill('admin');
  await page.getByPlaceholder('Password').fill('admin123');
  await page.getByRole('button', { name: 'Access Admin Dashboard' }).click();
  await expect(page).toHaveURL(/\/admin\/dashboard/);
}

async function signOut(page) {
  await page.getByRole('button', { name: /Sign out/ }).click();
  await expect(page.getByRole('link', { name: 'Student', exact: true })).toBeVisible();
}

test('public campus pages, direct URLs and 404 work without console errors', async ({ page }) => {
  const monitor = watchBrowser(page);

  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Student notice board' })).toBeVisible();

  await page.goto('/campus');
  await expect(page.getByRole('heading', { name: 'Campus services' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Lost & Found' }).first()).toBeVisible();

  await page.goto('/campus/housing');
  await expect(page.getByRole('heading', { name: 'Accommodation' })).toBeVisible();
  const cards = page.locator('.campus-listing');
  await expect(cards.first()).toBeVisible();
  await cards.first().click();
  await expect(page).toHaveURL(/\/campus\/item\/\d+/);
  await expect(page.locator('h1')).toBeVisible();
  await page.reload();
  await expect(page.locator('h1')).toBeVisible();

  await page.goto('/campus/jobs');
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Jobs & internships' })).toBeVisible();

  await page.goto('/this-page-does-not-exist');
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible();

  monitor.assertClean();
});

test('unified search returns both notices and campus services', async ({ page }) => {
  const monitor = watchBrowser(page);
  await page.goto('/search?q=demo');
  await expect(page.getByRole('heading', { name: /^Results \(/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /Official notices/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /Campus services/ })).toBeVisible();
  await expect(page.locator('.campus-listing').first()).toBeVisible();
  monitor.assertClean();
});

test('student creates a draft, publishes it and a manager approves it', async ({ page }) => {
  const monitor = watchBrowser(page);
  const title = `E2E draft ${Date.now()}`;
  await signInStudent(page);

  await page.goto('/campus/new/lost');
  await expect(page.getByRole('heading', { name: 'Submit Lost & Found' })).toBeVisible();
  await page.getByLabel('Space').selectOption({ index: 1 });
  await page.getByLabel('Title').fill(title);
  await page.getByLabel('Description').fill('Created by the Playwright end-to-end test.');
  await page.getByLabel('Status').selectOption('Found');
  await page.getByLabel('Item category').selectOption('Electronics');
  await page.getByLabel('Location').fill('Library entrance');
  await page.getByLabel('Lost/found date').fill(new Date().toISOString().slice(0, 10));
  await page.locator('input[type="file"]').setInputFiles({ name: 'e2e.png', mimeType: 'image/png', buffer: PNG });
  await expect(page.getByText('1 file(s) uploaded.')).toBeVisible();
  await page.getByRole('button', { name: 'Save draft' }).click();
  await expect(page).toHaveURL(/\/campus\/account/);

  const draft = page.locator('article', { hasText: title });
  await expect(draft).toBeVisible();
  await expect(draft.getByText('draft', { exact: true })).toBeVisible();
  await draft.getByRole('button', { name: 'Publish' }).click();
  await expect(page.getByText('Listing submitted for review.')).toBeVisible();

  await signOut(page);
  await signInAdmin(page);
  await page.goto('/campus/account');
  const pending = page.locator('article', { hasText: title });
  await expect(pending).toBeVisible();
  await pending.getByRole('button', { name: 'approved', exact: true }).click();
  await expect(page.getByText('Listing approved.')).toBeVisible();

  await signOut(page);
  await page.goto('/campus/lost');
  await expect(page.getByRole('link', { name: new RegExp(title) })).toBeVisible();
  await page.getByRole('link', { name: new RegExp(title) }).click();
  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  monitor.assertClean();
});

test('a student can submit an identity-verified claim and a manager can approve it', async ({ page }) => {
  const monitor = watchBrowser(page);
  const claimant = `E2E Claimant ${Date.now()}`;
  await signInStudent(page);

  await page.goto('/campus/lost');
  await page.getByLabel('Status').selectOption('Found');
  const found = page.locator('.campus-listing', { hasText: 'Found · DEMO' }).first();
  await expect(found).toBeVisible();
  await found.click();
  await expect(page).toHaveURL(/\/campus\/item\/\d+/);
  await expect(page.getByLabel('Request type')).toHaveValue('claim');

  await page.getByLabel('Message').fill('This item belongs to me; I lost it in the library.');
  await page.getByLabel('Full name').fill(claimant);
  await page.getByLabel('College ID / roll number').fill('FC-E2E-001');
  await page.getByLabel('Email').fill('e2e.claimant@example.invalid');
  await page.getByLabel('Ownership proof').fill('There is a blue sticker under the left ear cup.');
  await page.getByRole('button', { name: 'Send request' }).click();
  await expect(page.getByText(/Claim submitted/)).toBeVisible();

  await signOut(page);
  await signInAdmin(page);
  await page.goto('/campus/account');
  await expect(page).toHaveURL(/\/campus\/account/);
  await page.getByRole('tab', { name: 'Claims & requests' }).click();
  const claim = page.locator('article', { hasText: claimant });
  await expect(claim).toBeVisible();
  await claim.getByRole('checkbox').check();
  await claim.getByRole('button', { name: 'Approve', exact: true }).click();
  await expect(page.getByText('Request approved.')).toBeVisible();
  monitor.assertClean();
});

test('recovery pages report honest behaviour without SMTP and reject missing tokens', async ({ page }) => {
  await page.goto('/forgot-password');
  await page.getByLabel('Username').fill('demo_student');
  await page.getByRole('button', { name: 'Prepare reset link' }).click();
  await expect(page.getByText(/not configured on this server/i)).toBeVisible();

  await page.goto('/reset-password');
  await expect(page.getByText(/needs a valid reset token/i)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reset password' })).toBeDisabled();

  await page.goto('/verify-email');
  await expect(page.getByText(/needs a verification token/i)).toBeVisible();
});

test('navigation and forms do not overflow at 320, 375, 768 and desktop widths', async ({ page }) => {
  const pages = ['/', '/campus', '/campus/housing', '/search', '/student/login', '/forgot-password'];
  for (const width of [320, 375, 768, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    for (const path of pages) {
      await page.goto(path);
      await page.waitForLoadState('networkidle');
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, `${path} overflows at ${width}px`).toBeLessThanOrEqual(1);
    }
  }

  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/campus');
  const toggle = page.getByRole('button', { name: 'Toggle navigation' });
  await expect(toggle).toBeVisible();
  await toggle.click();
  await expect(page.getByRole('link', { name: 'Search', exact: true })).toBeVisible();
});
