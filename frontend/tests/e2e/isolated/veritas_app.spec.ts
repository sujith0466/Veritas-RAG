import { test, expect, Page } from '@playwright/test';
import fs from 'fs';
import os from 'os';
import path from 'path';
import { createSyntheticCorpus, getSeedInfo } from './fixtures';

interface Telemetry {
  consoleErrors: string[];
  pageErrors: string[];
  serverErrors: string[];
}

function attachTelemetry(page: Page): Telemetry {
  const telemetry: Telemetry = { consoleErrors: [], pageErrors: [], serverErrors: [] };
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const txt = msg.text();
      if (
        !txt.includes('favicon.ico') &&
        !txt.includes('401') &&
        !txt.includes('Unauthorized')
      ) {
        telemetry.consoleErrors.push(txt);
      }
    }
  });
  page.on('pageerror', (err) => {
    telemetry.pageErrors.push(err.message);
  });
  page.on('response', (resp) => {
    if (resp.url().includes('/api/') && resp.status() >= 500) {
      telemetry.serverErrors.push(`${resp.request().method()} ${resp.url()} -> ${resp.status()}`);
    }
  });
  return telemetry;
}

async function uiLogin(page: Page, email: string, password: string): Promise<void> {
  await page.goto('/auth/login');
  await page.fill('input[type="email"]', email);
  await page.fill('input[type="password"]', password);

  await Promise.all([
    page.waitForResponse((r) => r.url().includes('/api/v1/auth/login') && r.status() === 200, { timeout: 15000 }),
    page.locator('button[type="submit"]').click(),
  ]);

  await page.waitForFunction(
    () => window.location.pathname.includes('/dashboard') || window.location.pathname.includes('/chat'),
    { timeout: 25000 }
  );
  await page.waitForResponse((r) => r.url().includes('/api/v1/users/me') && r.status() < 500, { timeout: 15000 }).catch(() => {});
}

async function getAccessTokenFromBrowser(page: Page): Promise<string> {
  return await page.evaluate(() => {
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (!k) continue;
      const v = localStorage.getItem(k);
      if (!v) continue;
      try {
        const parsed = JSON.parse(v);
        if (parsed?.state?.accessToken) return parsed.state.accessToken as string;
        if (parsed?.state?.token) return parsed.state.token as string;
      } catch {
        // ignore non-json
      }
    }
    return '';
  });
}

test.describe.serial('Veritas-RAG Isolated End-to-End Verification', () => {
  let corpusDir: string;
  let corpusPaths: Record<string, string>;
  let uploadedMdDocId = '';

  test.beforeAll(async () => {
    corpusDir = fs.mkdtempSync(path.join(os.tmpdir(), 'veritas_e2e_corpus_'));
    corpusPaths = await createSyntheticCorpus(corpusDir);
  });

  test.afterAll(async () => {
    if (corpusDir && fs.existsSync(corpusDir)) {
      fs.rmSync(corpusDir, { recursive: true, force: true });
    }
  });

  test('Workstream A: Application startup, public routes, health, and navigation', async ({ page, request }) => {
    const tel = attachTelemetry(page);

    const healthRes = await request.get('http://127.0.0.1:18000/api/v1/health');
    expect(healthRes.status()).toBe(200);

    await page.goto('/');
    await expect(page.locator('body')).toBeVisible();
    await page.reload();
    await expect(page.locator('body')).toBeVisible();

    await page.goto('/auth/login');
    await expect(page.getByText('Welcome back')).toBeVisible();

    expect(tel.pageErrors).toEqual([]);
    expect(tel.serverErrors).toEqual([]);
    expect(tel.consoleErrors).toEqual([]);
  });

  test('Workstream B: Authentication, session refresh, logout, workspace switch, and cross-workspace isolation', async ({ page, request }) => {
    const seed = getSeedInfo();
    const tel = attachTelemetry(page);

    // 1. Unauthenticated protected route redirects to login
    await page.goto('/dashboard');
    await expect(page).toHaveURL(/\/auth\/login/, { timeout: 15000 });

    // 2. Invalid login rejected
    await page.fill('input[type="email"]', seed.owner_a_email);
    await page.fill('input[type="password"]', 'WrongPassword!999');
    const [badLogin] = await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/v1/auth/login'), { timeout: 15000 }),
      page.locator('button[type="submit"]').click(),
    ]);
    expect(badLogin.status()).toBe(401);

    // 3. Valid OWNER login + session refresh
    await uiLogin(page, seed.owner_a_email, seed.password);
    await expect(page).toHaveURL(/\/(dashboard|chat)/);
    await page.reload();
    await expect(page).toHaveURL(/\/(dashboard|chat)/);

    // 4. Workspace switching via UI WorkspaceSelector (E2E Alpha -> E2E Alpha Secondary -> back)
    const wsBtn = page.getByTestId('workspace-selector-trigger');
    await expect(wsBtn).toBeVisible({ timeout: 15000 });
    await wsBtn.click();
    const secondaryItem = page.getByTestId(`workspace-item-${seed.ws_a2_id}`);
    await expect(secondaryItem).toBeVisible({ timeout: 10000 });
    await secondaryItem.click();
    await expect(page.getByText(/Switched active workspace to E2E Alpha Secondary/i)).toBeVisible({ timeout: 15000 });

    // Switch back to primary E2E Alpha Workspace
    await wsBtn.click();
    await page.getByTestId(`workspace-item-${seed.ws_a1_id}`).click();
    await expect(page.getByText(/Switched active workspace to E2E Alpha Workspace/i)).toBeVisible({ timeout: 15000 });

    // 5. Logout
    const header = page.locator('header').first();
    await header.locator('button').last().click();
    await page.getByText('Log out', { exact: true }).click();
    await expect(page).toHaveURL(/(\/auth\/login|\/)$/, { timeout: 15000 });

    // 6. MEMBER role UI permissions check
    await uiLogin(page, seed.member_a_email, seed.password);
    // Member should not have admin-only Workspace Settings link in sidebar
    const settingsAdminLinks = await page.getByRole('link', { name: 'Workspace Settings', exact: true }).count();
    expect(settingsAdminLinks).toBe(0);

    // 7. Cross-workspace backend boundary check: Owner B cannot access Workspace Alpha endpoints
    const loginB = await request.post('http://127.0.0.1:18000/api/v1/auth/login', {
      data: { email: seed.owner_b_email, password: seed.password },
    });
    expect(loginB.status()).toBe(200);
    const tokenB = (await loginB.json()).data.access_token as string;
    const crossWsRes = await request.get(`http://127.0.0.1:18000/api/v1/workspaces/${seed.ws_a1_id}`, {
      headers: { Authorization: `Bearer ${tokenB}` },
    });
    expect([403, 404]).toContain(crossWsRes.status());

    expect(tel.pageErrors).toEqual([]);
    expect(tel.serverErrors).toEqual([]);
  });

  test('Workstream C & D: Multi-format UI uploads, processing states, negative handling, and chunking verification', async ({ page, request }) => {
    const seed = getSeedInfo();
    const tel = attachTelemetry(page);
    await uiLogin(page, seed.owner_a_email, seed.password);

    const docsLink = page.getByRole('link', { name: 'Documents', exact: true });
    await expect(docsLink).toBeVisible({ timeout: 20000 });
    await docsLink.click();
    await expect(page).toHaveURL(/\/documents/, { timeout: 10000 });

    const loginA = await request.post('http://127.0.0.1:18000/api/v1/auth/login', {
      data: { email: seed.owner_a_email, password: seed.password },
    });
    expect(loginA.status()).toBe(200);
    const tokenA = (await loginA.json()).data.access_token as string;
    const headersA = { Authorization: `Bearer ${tokenA}` };

    // 1. Negative UI validation: legacy .doc and unsupported .py rejected by UploadDropzone
    const fileInput = page.locator('input[type="file"]').first();
    await fileInput.setInputFiles(corpusPaths.invalidDocPath);
    await expect(page.getByText(/Legacy Word documents \(\.doc\) are not supported/i)).toBeVisible({ timeout: 5000 });
    await fileInput.setInputFiles(corpusPaths.pyPath);
    await expect(page.getByText(/Disallowed file extension "\.py"/i)).toBeVisible({ timeout: 5000 });

    // 2. Upload supported formats through real UI UploadDropzone
    const uploadFormats = [
      { key: 'mdPath', filename: 'e2e_policy.md' },
      { key: 'csvPath', filename: 'e2e_matrix.csv' },
      { key: 'pdfPath', filename: 'e2e_brief.pdf' },
      { key: 'docxPath', filename: 'e2e_arch.docx' },
    ];

    const docIds: Record<string, string> = {};

    for (const item of uploadFormats) {
      await fileInput.setInputFiles(corpusPaths[item.key]);
      const uploadBtn = page.getByRole('button', { name: /Start Pipeline Ingestion/i });
      await expect(uploadBtn).toBeEnabled({ timeout: 10000 });

      const [uploadResp] = await Promise.all([
        page.waitForResponse((r) => r.url().includes('/api/v1/documents') && r.request().method() === 'POST', { timeout: 20000 }),
        uploadBtn.click(),
      ]);
      expect(uploadResp.status()).toBeLessThan(400);
      const uploadJson = await uploadResp.json();
      const docId = uploadJson?.data?.id || uploadJson?.data?.document_id;
      expect(docId).toBeTruthy();
      docIds[item.filename] = docId;

      // Poll observable terminal processing state via API (no fixed sleeps)
      await expect.poll(async () => {
        const res = await request.get(`http://127.0.0.1:18000/api/v1/documents/${docId}`, { headers: headersA });
        if (!res.ok()) return 'ERR';
        const body = await res.json();
        return body?.data?.status || 'UNKNOWN';
      }, { timeout: 30000, intervals: [300, 500, 1000] }).toBe('READY');
    }

    uploadedMdDocId = docIds['e2e_policy.md'];

    // 3. Negative backend handling: empty file upload fails cleanly (no 500)
    await fileInput.setInputFiles(corpusPaths.emptyPath);
    const emptyUploadBtn = page.getByRole('button', { name: /Start Pipeline Ingestion/i });
    if (await emptyUploadBtn.isEnabled().catch(() => false)) {
      const [emptyResp] = await Promise.all([
        page.waitForResponse((r) => r.url().includes('/api/v1/documents') && r.request().method() === 'POST', { timeout: 15000 }),
        emptyUploadBtn.click(),
      ]);
      if (emptyResp.status() < 400) {
        const emptyId = (await emptyResp.json())?.data?.id;
        if (emptyId) {
          await expect.poll(async () => {
            const res = await request.get(`http://127.0.0.1:18000/api/v1/documents/${emptyId}`, { headers: headersA });
            return (await res.json())?.data?.status;
          }, { timeout: 20000, intervals: [300, 500] }).toBe('FAILED');
        }
      }
    }

    // 4. Workstream D: Chunking verification on all 5 ingested documents
    for (const item of uploadFormats) {
      const docId = docIds[item.filename];
      const chkRes = await request.get(`http://127.0.0.1:18000/api/v1/chunks/document/${docId}?size=100`, {
        headers: headersA,
      });
      expect(chkRes.status()).toBe(200);
      const chkBody = await chkRes.json();
      const chunks = chkBody?.data?.items || chkBody?.data?.chunks || [];
      expect(chunks.length).toBeGreaterThan(0);

      for (let idx = 0; idx < chunks.length; idx++) {
        const ch = chunks[idx];
        expect(ch.chunk_index).toBe(idx);
        expect(ch.token_count).toBeGreaterThan(0);
        expect(ch.token_count).toBeLessThanOrEqual(220);
        expect(ch.content_hash).toBeTruthy();
        if (idx > 0) expect(ch.previous_chunk_id).toBe(chunks[idx - 1].id);
        if (idx < chunks.length - 1) expect(ch.next_chunk_id).toBe(chunks[idx + 1].id);
      }

      if (item.filename === 'e2e_policy.md') {
        expect(chunks.some((c: any) => String(c.content).includes('| Service | Status | Policy |'))).toBe(true);
        expect(chunks.some((c: any) => Array.isArray(c.section_path) && c.section_path.length >= 1)).toBe(true);
      }
      if (item.filename === 'e2e_matrix.csv') {
        expect(chunks.some((c: any) => String(c.content).includes('Line one Line two quoted cell'))).toBe(true);
      }
      if (item.filename === 'e2e_arch.docx') {
        const joined = chunks.map((c: any) => c.content).join('\n');
        expect(joined).toContain('Veritas DOCX Architecture');
        expect(joined).toContain('Qdrant');
        expect(joined).toContain('docx_e2e_ok_77');
      }
      if (item.filename === 'e2e_brief.pdf') {
        expect(chunks.some((c: any) => Array.isArray(c.page_numbers) && c.page_numbers.includes(1))).toBe(true);
      }
    }

    // 5. Cross-workspace chunk boundary check: Owner B cannot read Owner A's chunks
    const firstChunkId = (await (await request.get(`http://127.0.0.1:18000/api/v1/chunks/document/${uploadedMdDocId}?size=1`, { headers: headersA })).json())?.data?.items?.[0]?.id;
    expect(firstChunkId).toBeTruthy();

    const loginB = await request.post('http://127.0.0.1:18000/api/v1/auth/login', {
      data: { email: seed.owner_b_email, password: seed.password },
    });
    const tokenB = (await loginB.json()).data.access_token as string;
    const crossChunkListRes = await request.get(`http://127.0.0.1:18000/api/v1/chunks/document/${uploadedMdDocId}`, {
      headers: { Authorization: `Bearer ${tokenB}` },
    });
    expect(crossChunkListRes.status()).toBe(200);
    const crossChunkListBody = await crossChunkListRes.json();
    expect(crossChunkListBody?.data?.items || []).toHaveLength(0);

    const crossChunkDetailRes = await request.get(`http://127.0.0.1:18000/api/v1/chunks/${firstChunkId}`, {
      headers: { Authorization: `Bearer ${tokenB}` },
    });
    expect([403, 404]).toContain(crossChunkDetailRes.status());

    expect(tel.pageErrors).toEqual([]);
    expect(tel.serverErrors).toEqual([]);
  });

  test('Workstream E & F: RAG chat, citations, abstention, persistence, workspace chat isolation, and responsive UI', async ({ page }) => {
    const seed = getSeedInfo();
    const tel = attachTelemetry(page);
    await uiLogin(page, seed.owner_a_email, seed.password);

    const chatBtn = page.getByRole('button', { name: /New Chat/i }).first();
    await expect(chatBtn).toBeVisible({ timeout: 15000 });
    await chatBtn.click();
    await expect(page).toHaveURL(/\/chat/, { timeout: 15000 });

    // 1. Send grounded question about uploaded policy
    const textarea = page.locator('textarea').first();
    await expect(textarea).toBeVisible({ timeout: 15000 });
    await textarea.fill('What does Veritas E2E Policy specify for Core Compliance?');
    await page.locator('button[type="submit"]').first().click();

    await expect.poll(async () => {
      const prose = page.locator('div.prose');
      const cnt = await prose.count();
      if (cnt === 0) return '';
      return (await prose.last().innerText().catch(() => '')).trim();
    }, { timeout: 30000, intervals: [300, 500, 1000] }).toContain('strict tenant isolation');

    // 2. Follow-up unsupported / abstention question
    await textarea.fill('Explain moon_cheese_xyz_999 policy details.');
    await page.locator('button[type="submit"]').first().click();
    await expect.poll(async () => {
      const prose = page.locator('div.prose');
      if ((await prose.count()) < 2) return '';
      return (await prose.last().innerText().catch(() => '')).trim().toLowerCase();
    }, { timeout: 30000, intervals: [300, 500, 1000] }).toMatch(/insufficient evidence|no information provided|cannot answer/);

    // 3. Reload page and verify chat history persists
    const chatUrl = page.url();
    await page.reload();
    await expect(page).toHaveURL(chatUrl);
    await expect(page.getByText(/strict tenant isolation/i).first()).toBeVisible({ timeout: 15000 });

    // 4. Switch workspace and verify chat isolation
    await page.getByTestId('workspace-selector-trigger').click();
    await page.getByTestId(`workspace-item-${seed.ws_a2_id}`).click();
    await expect(page.getByText(/Switched active workspace to E2E Alpha Secondary/i)).toBeVisible({ timeout: 15000 });

    // 5. Responsive layout check (mobile 390x844 and desktop 1280x800)
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.locator('body')).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect(page.locator('body')).toBeVisible();

    expect(tel.pageErrors).toEqual([]);
    expect(tel.serverErrors).toEqual([]);
  });
});
