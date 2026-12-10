const { test, expect } = require("@playwright/test");

const course = "psychology:study-plans/courses/PSY-105-observation-pilot.md";
const learnerPage = "/ui/learner/index.html";

async function runSession(page, url) {
  await page.goto(url);
  const run = page.getByRole("button", { name: "Run session" });
  const [response] = await Promise.all([
    page.waitForResponse((response) =>
      new URL(response.url()).pathname === "/api/session/start" && response.request().method() === "POST"
    ),
    run.click()
  ]);
  expect(response.ok()).toBe(true);
  await expect(run).toBeEnabled({ timeout: 30_000 });
}

test("adult can study the authored lesson and attempt all three practices", async ({ page }) => {
  await runSession(page, learnerPage);
  await page.getByLabel("Source", { exact: true }).selectOption("psychology");
  await page.getByLabel("Course", { exact: true }).selectOption(course);
  await expect(page.getByRole("heading", { name: "Start the class" })).toBeVisible();
  await expect(page.locator("#responseForm")).toBeHidden();
  await expect(page.locator("#founderOpen")).toBeHidden();
  await page.getByRole("button", { name: "Open lecture", exact: true }).click();
  await expect(page.locator("#lecture-title")).toBeFocused();

  const lesson = page.frameLocator("#authoredLecture");
  await expect(lesson.getByRole("heading", { level: 1, name: /PSY-105 pilot/ })).toBeVisible();
  await expect(lesson.getByText(/Watch MIT Lecture 7 from 0:28 to 3:10/)).toBeVisible();
  await expect(lesson.getByRole("link", { name: "MIT Lecture 7", exact: true })).toHaveAttribute("href", /^https:\/\/ocw\.mit\.edu\/.+\/lecture-7-attention\/$/);
  await expect(lesson.getByRole("link", { name: "MIT transcript, pp. 1–2" })).toHaveAttribute("href", /^https:\/\/ocw\.mit\.edu\/.+\.pdf$/);
  const assignedLinks = [
    ["James, chapter XI", "https://psychclassics.yorku.ca/James/Principles/prin11.htm"],
    ["Simons and Chabris publisher record", "https://journals.sagepub.com/doi/10.1068/p281059"],
    ["Simons and Chabris coauthor-hosted copy", "https://www.chabris.com/Simons1999.pdf"],
    ["Simons follow-up abstract", "https://pubmed.ncbi.nlm.nih.gov/23397479/"],
    ["Simons follow-up on PubMed Central", "https://pmc.ncbi.nlm.nih.gov/articles/PMC3563049/"]
  ];
  for (const [name, href] of assignedLinks) {
    await expect(lesson.getByRole("link", { name, exact: true })).toHaveAttribute("href", href);
  }
  await expect(lesson.getByRole("table").first().getByRole("row")).toHaveCount(9);

  await page.getByRole("button", { name: "Assessment", exact: true }).click();
  const assessment = page.frameLocator("#authoredAssessment");
  await expect(assessment.getByRole("heading", { name: "Observation pilot assessment" })).toBeVisible();
  for (const [index, name] of ["worked coding lab", "immediate transfer", "delayed solo practice"].entries()) {
    const draft = assessment.getByRole("textbox", { name: `Draft for ${name}` });
    const feedback = assessment.locator("details").nth(index);
    await expect(feedback).toHaveJSProperty("open", false);
    await draft.fill(`Fictional rehearsal response for ${name}.`);
    await expect(draft).toHaveValue(`Fictional rehearsal response for ${name}.`);
    await draft.press("Tab");
    await expect(feedback.getByText("Show feedback", { exact: true })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(feedback).toHaveJSProperty("open", true);
  }
  await expect(assessment.getByText(/Both falsely report an alert in run 4/)).toBeVisible();
  await expect(assessment.getByRole("heading", { name: "Analytic rubric and follow-up" })).toBeVisible();

  await page.getByLabel("Source", { exact: true }).selectOption("game-development");
  await expect(page.locator("#authoredAssessment")).toBeHidden();
  await page.getByRole("button", { name: "Lesson", exact: true }).click();
  await expect(page.locator("#responseForm")).toBeVisible();
});

for (const [audience, metadataKey] of [["minor", "minorURL"], ["adult without opt-in", "adultNoOptInURL"]]) {
  test(`${audience} sees the live catalog with both authored documents denied`, async ({ page, request }, testInfo) => {
    const url = testInfo.config.metadata[metadataKey];
    await runSession(page, `${url}${learnerPage}`);
    await expect(page.locator('#sourceSelect option[value="game-development"]')).toHaveCount(1);
    await expect(page.locator('#sourceSelect option[value="psychology"]')).toHaveCount(0);
    for (const view of ["lesson", "assessment"]) {
      const response = await request.get(`${url}/learner-preview/${view}?course=${encodeURIComponent(course)}`);
      expect(response.status()).toBe(404);
    }
  });
}
