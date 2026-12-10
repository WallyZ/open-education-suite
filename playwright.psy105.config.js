const path = require("node:path");
const { defineConfig } = require("@playwright/test");
const shared = require("./playwright.config");

const adultURL = "http://127.0.0.1:18811";
const minorURL = "http://127.0.0.1:18812";
const adultNoOptInURL = "http://127.0.0.1:18813";

function learnerBridge(url, audience) {
  const context = path.join(process.env.TEMP, `${audience}.json`);
  return {
    command:
      "powershell.exe -NoProfile -ExecutionPolicy Bypass " +
      "-File .\\scripts\\start_learner_ui_bridge.ps1 -RepoRoot . -HostName 127.0.0.1 " +
      `-Port ${new URL(url).port} -AudienceContextPath "${context}"`,
    url: `${url}/ui/learner/index.html`,
    reuseExistingServer: false,
    timeout: 120_000
  };
}

module.exports = defineConfig({
  ...shared,
  testMatch: "**/psy105-live.js",
  outputDir: path.join(process.env.TEMP, "playwright-output"),
  use: { ...shared.use, baseURL: adultURL, video: "off" },
  webServer: [
    learnerBridge(adultURL, "adultOptIn"),
    learnerBridge(minorURL, "minorMale"),
    learnerBridge(adultNoOptInURL, "adultNoOptIn")
  ],
  metadata: { minorURL, adultNoOptInURL }
});
