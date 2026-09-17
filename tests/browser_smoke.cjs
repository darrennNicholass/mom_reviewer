// UI smoke checks use synthetic credentials and a mocked review response.
// The Python integration test separately exercises the real processing pipeline.
const { chromium } = require('../data/browser-tools/node_modules/playwright');
const { spawn } = require('node:child_process');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const root = path.resolve(__dirname, '..');
const password = 'synthetic-browser-password';
const base = 'http://127.0.0.1:8123';
const artifacts = path.join(root, 'output', 'browser');
fs.mkdirSync(artifacts, { recursive: true });
const server = spawn(process.env.PYTHON || 'python', ['-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', '8123', '--no-access-log'], {
  cwd: root, windowsHide: true, stdio: 'ignore', env: { ...process.env, APP_ENV: 'development', MEMBER_PASSWORD: password,
    APP_RUNTIME: 'vercel', VERCEL: '0', MAX_UPLOAD_MB: '4', EMBEDDING_MODEL_DIR: path.join(artifacts, 'nonexistent-model'),
    REFERENCE_BUNDLE_PATH: path.join(artifacts, 'nonexistent.zip'), REFERENCE_BUNDLE_URL: '', OPENAI_API_KEY: '' },
});
let browser;
(async () => {
  for (let i = 0; i < 120; i++) {
    if (server.exitCode !== null) throw new Error('Synthetic UI server exited');
    try { if ((await fetch(base + '/health')).ok) break; } catch {}
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  browser = await chromium.launch({ headless: true, executablePath: process.env.BROWSER_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe' });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [], calls = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => calls.push(new URL(request.url()).pathname));
  await page.goto(base);
  await page.locator('#member-choice').waitFor();
  await page.screenshot({ path: path.join(artifacts, 'access-desktop.png'), fullPage: true });
  await page.locator('#demo-choice').click();
  await page.locator('#demo-review-button').click();
  assert.equal(await page.locator('#rule-findings .finding').count(), 2);
  assert.equal(await page.locator('#ai-findings .finding').count(), 1);
  assert(!calls.some(p => p.startsWith('/auth') || p === '/review'), 'Demo must never call backend APIs');
  await page.screenshot({ path: path.join(artifacts, 'demo-result-desktop.png'), fullPage: true });
  for (const width of [320, 375, 768]) {
    await page.setViewportSize({ width, height: 900 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `Result overflow at ${width}`);
  }
  await page.screenshot({ path: path.join(artifacts, 'demo-result-mobile.png'), fullPage: true });
  await page.locator('#result-back').click();
  await page.locator('#demo-view [data-action="home"]').click();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.screenshot({ path: path.join(artifacts, 'access-mobile.png'), fullPage: true });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.locator('#member-choice').click();
  await page.locator('#password').fill('wrong-password');
  await page.locator('#login-button').click();
  await page.locator('#login-error').waitFor();
  assert.match(await page.locator('#login-error').textContent(), /Incorrect password/);
  await page.locator('#password').fill(password);
  await page.locator('#login-button').click();
  await page.locator('#upload-view').waitFor();
  assert.match(await page.locator('#file-limit').textContent(), /4 MiB/);
  await page.locator('#file-input').setInputFiles({ name: 'example.txt', mimeType: 'text/plain', buffer: Buffer.from('synthetic') });
  assert.match(await page.locator('#upload-error').textContent(), /Choose a PDF/);
  await page.locator('#file-input').setInputFiles({ name: 'empty.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(0) });
  assert.match(await page.locator('#upload-error').textContent(), /empty/);
  await page.locator('#file-input').setInputFiles({ name: 'example.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 synthetic') });
  await page.screenshot({ path: path.join(artifacts, 'upload-mobile.png'), fullPage: true });
  await page.route('**/review', async route => {
    await new Promise(resolve => setTimeout(resolve, 400));
    await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: 'Synthetic service unavailable. Please try again.' }) });
  });
  await page.locator('#review-button').click();
  await page.locator('#loading-view').waitFor();
  await page.locator('#upload-error').waitFor();
  assert.match(await page.locator('#upload-error').textContent(), /unavailable/);
  await page.unroute('**/review');
  await page.route('**/review', route => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({
    source_file: 'synthetic.pdf', rule_based_issues: [], llm_findings: [{ category: 'Synthetic finding', severity: 'warning', message: '<img src=x onerror=alert(1)>' }],
    llm_overall_verdict: 'Synthetic browser test result.', llm_ready_for_legal: false,
  }) }));
  await page.locator('#review-button').click();
  await page.locator('#result-view').waitFor();
  assert.equal(await page.locator('#ai-findings img').count(), 0);
  assert.match(await page.locator('#ai-findings').textContent(), /<img/);
  await page.locator('#result-back').click();
  await page.locator('#upload-view [data-action="logout"]').click();
  await page.locator('#access-view').waitFor();
  assert.equal((await page.request.post(base + '/review')).status(), 401);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ browser: 'Chromium/Edge', demo_api_calls: 0, responsive_widths: [320, 375, 768, 1440], login_logout: 'passed', upload_errors_loading_result: 'passed', xss_text_rendering: 'passed', javascript_errors: errors.length }));
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(async () => {
  if (browser) await browser.close();
  server.kill();
});
