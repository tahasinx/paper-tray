import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:8011', launchOptions: { executablePath: process.env.CHROME_PATH || undefined, args: ['--no-proxy-server'] } },
  webServer: { command: `rm -rf data/e2e.db* && ${process.env.PYTHON ?? 'python'} -m uvicorn --factory paper_tray.app:create_app --port 8011`, cwd: '..', env: { DATABASE_URL: 'sqlite:///data/e2e.db' }, url: 'http://127.0.0.1:8011/health', timeout: 180_000, reuseExistingServer: false },
});
