import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// Screenshots go to SHOTS when it is set, as in ui.spec.ts.
const shots = process.env.SHOTS ?? "test-results/shots";

async function accessible(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    .analyze();
  expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`)).toEqual([]);
}

test("Across machines reads one row per machine under each choice, with its summary", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("?page=compare");
  await expect(page).toHaveTitle(/^Across machines · /);
  // It belongs to Benchmarks: the masthead marks Benchmarks, and the catalogue stays beside it.
  await expect(
    page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Benchmarks" }),
  ).toHaveAttribute("aria-current", "page");
  const solvers = page.getByRole("region", { name: "Solver", exact: true }).getByRole("table");
  await expect(solvers.getByRole("columnheader")).toHaveText([
    "Machine",
    "Source",
    "Ratio",
    "95% interval",
    /Interval drawn around 1$/, // the words faster and slower above the graphic are hidden from a screen reader
    "Reading",
  ]);
  // The rowgroup header names the choice and its range over the machines where the difference is clear.
  const pardiso = solvers.getByRole("rowgroup").filter({ hasText: "PyPardiso against SuperLU" });
  // At smoke size the solvers cannot show a difference, so the headline says so and takes no colour.
  await expect(pardiso.locator(".ratio-summary")).toHaveText(
    "Too small to judge at this size: 1.21 to 19.9x slower on 2 machines, 2 OSes",
  );
  await expect(pardiso.locator(".ratio-summary")).not.toHaveClass(/worse/);
  const windows = pardiso.getByRole("row").filter({ hasText: "GitHub win25-vs2026" });
  await expect(windows.getByRole("cell").nth(1)).toHaveText("19.9");
  await expect(windows.getByRole("cell").nth(2)).toHaveText("19.1 to 20.5");
  await expect(windows.getByRole("cell").last()).toContainText("19.9x slower");
  // A missing arm is no result, with its reason, never a zero.
  const mac = pardiso.getByRole("row").filter({ hasText: "GitHub macos26" });
  await expect(mac.getByRole("cell").nth(1)).toHaveText("–");
  await expect(mac.getByRole("cell").last()).toContainText("Not measured");
  await expect(mac.getByRole("cell").last()).toContainText("pypardiso did not install");
  // Hosted rows link the run that wrote them, beside its date, as Setup does.
  await expect(windows.getByRole("link", { name: "open the run", exact: true })).toHaveAttribute(
    "href",
    /actions\/runs\/43604589027$/,
  );
  await expect(windows).toContainText("Hosted");
  await expect(windows.locator(".ratio-source .ratio-meta")).toHaveText("Nov 14, 2026 · open the run");
  // Directions that disagree say so.
  const python = page.getByRole("region", { name: "Python version", exact: true });
  await expect(
    python.getByRole("rowgroup").filter({ hasText: "Python 3.12 against" }).locator(".ratio-summary"),
  ).toHaveText("Differs between machines: faster on 1 machine, slower on 1; no clear difference on 1");
  await page.screenshot({ path: `${shots}/comparisons-light.png`, fullPage: true });
  await accessible(page);
});

test("Benchmarks and Setup link to the comparisons", async ({ page }) => {
  await page.goto("?page=explorer");
  await page.getByRole("link", { name: "compare it across machines" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Across machines" })).toBeVisible();
  await page.goto("");
  await expect(page.getByRole("link", { name: "Does it hold on other machines?" })).toHaveAttribute(
    "href",
    "?page=compare",
  );
});

test("Without published ratios, the page says so and Benchmarks offers no link", async ({ page }) => {
  await page.route("**/data/ratios.json", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("?page=compare");
  await expect(page.locator("#main .empty")).toHaveText(/^No comparisons are published yet\./);
  await page.goto("?page=explorer");
  await expect(page.getByRole("heading", { level: 1, name: "Benchmarks" })).toBeVisible();
  await expect(page.getByRole("link", { name: "compare it across machines" })).toHaveCount(0);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`Across machines fits a phone in ${colorScheme} mode and passes axe`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme });
    await page.goto("?page=compare");
    await expect(page.locator(".ratio-row").first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: `${shots}/comparisons-phone-${colorScheme}.png`, fullPage: true });
    await accessible(page);
  });
}

test("Across machines in dark mode on a laptop passes axe", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("?page=compare");
  await expect(page.locator(".ratio-row").first()).toBeVisible();
  await page.screenshot({ path: `${shots}/comparisons-dark.png`, fullPage: true });
  await accessible(page);
});

test("One comparison run with two parameter sets shows two tables", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/data/ratios.json", async (route) => {
    const data = await (await route.fetch()).json();
    const solvers = data.comparisons.find((c: { id: string }) => c.id === "solvers");
    const medium = { ...solvers, key: "solvers-medium", params: [{ name: "Size", value: "medium", note: null }] };
    data.comparisons.splice(data.comparisons.indexOf(solvers) + 1, 0, medium);
    await route.fulfill({ json: data });
  });
  await page.goto("?page=compare");
  await expect(page.getByRole("heading", { level: 2, name: "Solver" })).toHaveCount(2);
  const ids = await page.locator(".ratio-comparison h3").evaluateAll((hs) => hs.map((h) => h.id));
  expect(new Set(ids).size).toBe(ids.length);
  expect(errors).toEqual([]);
});

test("On a phone the table keeps its semantics, labels every cell and reads in visual order", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("?page=compare");
  await expect(page.locator(".ratio-row").first()).toBeVisible();
  // Chromium's own accessibility tree, not Playwright's role engine, which ignores display:block.
  const cdp = await page.context().newCDPSession(page);
  const { nodes } = await cdp.send("Accessibility.getFullAXTree");
  const roles = nodes.filter((n) => !n.ignored).map((n) => n.role?.value);
  for (const role of ["table", "rowgroup", "row", "columnheader", "rowheader", "cell"])
    expect(roles, role).toContain(role);
  const row = page.locator(".ratio-row").first();
  const labels = await row
    .locator("td")
    .evaluateAll((tds) => tds.map((td) => getComputedStyle(td, "::before").content));
  expect(labels.filter((c) => c === "none" || c === "normal")).toEqual([]);
  // Focus follows the DOM, so each cell must sit no higher than the one before it.
  const tops = await row.locator("th, td").evaluateAll((cells) => cells.map((c) => c.getBoundingClientRect().top));
  expect(tops).toEqual([...tops].sort((a, b) => a - b));
});

test("The case most tables time is described once, above them", async ({ page }) => {
  await page.goto("?page=compare");
  await expect(page.locator(".ratio-row").first()).toBeVisible();
  await expect(page.getByText(/One demand and one impact method from scratch/)).toHaveCount(1);
  // A table that times another case still names it.
  const release = page.getByRole("region", { name: "bw2data release", exact: true });
  await expect(release.locator(".ratio-case")).toContainText("Database write");
});

test("On a phone each interval keeps its axis: faster, the line at 1, slower", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("?page=compare");
  const axis = page.locator(".ratio-row").first().locator(".ratio-axis");
  await expect(axis).toHaveText(["1", /faster\s*slower/]);
  await expect(axis.first()).toBeVisible();
  await expect(axis.last()).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(axis.first()).toBeHidden(); // the column header carries it on wider screens
});

for (const width of [320, 360, 390, 768]) {
  test(`At ${width}px every cell label names its own column and nothing overflows`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("?page=compare");
    await expect(page.locator(".ratio-row").first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const rows = await page.locator(".ratio-row").all();
    for (const row of rows) {
      const labels = await row.locator("td").evaluateAll((tds) => tds.map((td) => td.getAttribute("data-label") ?? ""));
      // A label that repeats another ("Interval" under "95% interval") reads as the same column twice.
      for (const a of labels)
        for (const b of labels) if (a !== b) expect(b.toLowerCase()).not.toContain(a.toLowerCase());
      const boxes = await row.locator("th, td").evaluateAll((cells) =>
        cells.map((c) => {
          const { left, right, top, bottom } = c.getBoundingClientRect();
          return { left, right, top, bottom };
        }),
      );
      for (const [i, a] of boxes.entries()) {
        expect(a.left).toBeGreaterThanOrEqual(0);
        expect(a.right).toBeLessThanOrEqual(width);
        for (const b of boxes.slice(i + 1))
          expect(
            a.right <= b.left + 0.5 || b.right <= a.left + 0.5 || a.bottom <= b.top + 0.5 || b.bottom <= a.top + 0.5,
          ).toBe(true);
      }
    }
  });
}

test("following the comparisons link inside Benchmarks moves focus to the page", async ({ page }) => {
  await page.goto("?page=explorer");
  const link = page.getByRole("link", { name: "compare it across machines" });
  await link.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Across machines" })).toBeVisible();
  await expect(page.locator("#main")).toBeFocused();
});

test("Back from Across machines returns to the Benchmarks overview", async ({ page }) => {
  await page.goto("?page=explorer");
  await page.getByRole("link", { name: "compare it across machines" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Across machines" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1, name: "Benchmarks" })).toBeVisible();
});

test("A row with peak memory shows it, and the key explains it", async ({ page }) => {
  await page.route("**/data/ratios.json", async (route) => {
    const data = await (await route.fetch()).json();
    data.comparisons[0].candidates[0].rows[0].peak_rss_bytes = { baseline: 512 * 2 ** 20, candidate: 640 * 2 ** 20 };
    await route.fulfill({ json: data });
  });
  await page.goto("?page=compare");
  await expect(page.locator(".compare-key dt", { hasText: "Peak RSS" })).toHaveCount(1);
  await expect(page.locator(".ratio-reading").getByText("Peak RSS 640 MiB against 512 MiB")).toHaveCount(1);
});
