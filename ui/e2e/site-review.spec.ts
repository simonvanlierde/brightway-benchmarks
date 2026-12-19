import { expect, type Page, test } from "@playwright/test";

const FIRST_SCORE = "?bench=bw2calc-bench-lca-singlescore-time-first-score-0523b3edee8d&p=ecoinvent&p=LCA";
const MULTI = "?bench=bw2calc-bench-lca-multiscores-time-scores-4f172f3e24a0&p=ecoinvent&p=3&p=MultiLCA";

async function chart(page: Page, url: string) {
  await page.goto(url);
  await page.locator(".chart svg").waitFor();
}

test("a chart chunk that failed to load is fetched again for the next benchmark", async ({ page }) => {
  // After a deploy the old chunk is gone: the first try fails, the next benchmark must not reuse that failure.
  await page.route("**/HistoryChart.*.js", (route) => route.fulfill({ status: 404 }));
  await page.goto(FIRST_SCORE);
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The chart did not load. Reload the page.");
  await expect(alert.getByText("Technical details")).toBeVisible();
  await page.unroute("**/HistoryChart.*.js");
  await page.getByRole("link", { name: "MultiLCA" }).first().click();
  await expect(page.locator(".chart svg")).toBeVisible();
});

test("the chart's code is requested with the benchmark's reports, before they arrive", async ({ page }) => {
  let reportsDone = false;
  let chunkAsked: boolean | undefined;
  page.on("requestfinished", (r) => {
    if (/\/data\/.+\/.+\.json$/.test(r.url())) reportsDone = true;
  });
  await page.route("**/data/*/**/*.json", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 500)); // slow reports
    await route.continue();
  });
  page.on("request", (r) => {
    if (/HistoryChart\.[\w-]+\.js$/.test(r.url())) chunkAsked ??= !reportsDone;
  });
  await chart(page, FIRST_SCORE);
  expect(chunkAsked).toBe(true);
});

test("a scroll region takes keyboard focus only while it has something to scroll", async ({ page }) => {
  const focusable = () => page.locator('[role="region"][tabindex="0"]');
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("?page=explorer");
  await page.locator("#python-support").waitFor();
  await expect(focusable()).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 800 });
  await expect(focusable()).toHaveCount(1);
  await expect(focusable()).toHaveAttribute("aria-label", "Python versions grid");
});

test("the data files are preloaded from the page, and fetched once", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (r) => {
    if (/\/data\/(index|guidance|ratios)\.json$/.test(r.url())) asked.push(new URL(r.url()).pathname);
  });
  await page.goto("");
  await page.locator(".install-set").waitFor();
  const preloads = await page
    .locator('link[rel="preload"][as="fetch"][crossorigin]')
    .evaluateAll((links) => links.map((l) => l.getAttribute("href")));
  expect(preloads).toEqual(["data/index.json", "data/guidance.json", "data/ratios.json"]);
  for (const name of ["index.json", "guidance.json", "ratios.json"])
    expect(
      asked.filter((p) => p.endsWith(name)),
      name,
    ).toHaveLength(1);
});

test("an empty check-grid cell is a hidden dash with text for a screen reader", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("?platform=linux");
  const grid = page.getByRole("region", { name: "Check grid" });
  await expect(grid.locator("td span[aria-label]")).toHaveCount(0);
  const empty = grid.getByRole("row").filter({ hasText: "Linux · Python 3.13" }).getByRole("cell").nth(1);
  await expect(empty).toHaveText(/–\s*not checked/);
  await expect(empty.locator('[aria-hidden="true"]')).toHaveText("–");
});

test("without guidance, Setup's heading is the site's name, as the masthead shows it", async ({ page }) => {
  await page.route("**/data/guidance.json", (route) => route.fulfill({ status: 404 }));
  await page.goto("");
  await expect(page.getByRole("main").getByRole("heading", { level: 1 })).toHaveText("Brightway Benchmarks");
});

test("Setup's solver nudge quotes the solver table's own figures", async ({ page }) => {
  await page.goto("?page=explorer");
  const cells = page.locator(".solver-evidence tbody td.num");
  await expect(cells).toHaveCount(3);
  const [umfpack, , superlu] = await cells.allTextContents();
  await page.goto("");
  const nudge = page.locator(".nudges li").filter({ hasText: "Which solver to install" });
  await expect(nudge).toContainText(`${superlu} with SciPy's SuperLU`);
  await expect(nudge).toContainText(`${umfpack} with UMFPACK`);
});

test("the skip link stays out of view at a larger text size until it has focus", async ({ page }) => {
  await page.goto("stories/solver-choice/");
  await page.evaluate(() => {
    document.documentElement.style.fontSize = "200%";
  });
  const skip = page.locator(".skip");
  expect(((await skip.boundingBox())?.y ?? 0) + ((await skip.boundingBox())?.height ?? 0)).toBeLessThanOrEqual(0);
  await page.keyboard.press("Tab");
  await expect(skip).toBeFocused();
  await expect.poll(async () => (await skip.boundingBox())?.y ?? -1).toBeGreaterThanOrEqual(0);
});

test("Copy and Copy latest are drawn as one kind of button", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("?platform=linux");
  await page.locator(".package-pins summary").click();
  const look = (name: string) =>
    page.getByRole("button", { name, exact: true }).evaluate((b) => {
      const s = getComputedStyle(b);
      return [s.borderLeftColor, s.fontWeight, s.fontSize]; // Copy has only a left border, inside the frame
    });
  expect(await look("Copy latest")).toEqual(await look("Copy"));
});

test("the solver story's commands copy", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("stories/solver-choice/");
  const box = page.locator(".install");
  await expect(box.getByRole("button", { name: "Copy" })).toHaveCount(5);
  await box.getByRole("button", { name: "Copy" }).nth(2).click();
  await expect(box.getByRole("status")).toHaveText("Copied the command");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("conda install -c conda-forge scikit-umfpack");
});

test("a solver's story bar has the colour its line has on the chart", async ({ page }) => {
  const hex = (rgb: string) =>
    `#${(rgb.match(/\d+/g) ?? []).map((n) => Number(n).toString(16).padStart(2, "0")).join("")}`;
  await page.goto("stories/solver-choice/");
  const bar = page.locator(".bars li").filter({ hasText: "Nothing extra (SciPy's SuperLU)" }).first().locator(".fill");
  const story = hex(await bar.evaluate((r) => getComputedStyle(r).fill));
  await chart(page, "?bench=bw2calc-conda-bench-lca-singlescore-time-first-scor-7266cbe9fcd4&p=ecoinvent&p=LCA");
  const strokes = await page
    .locator('.chart :is([data-mark="line"], [data-mark="dot"]) path')
    .evaluateAll((paths) => paths.map((p) => p.getAttribute("stroke")));
  const legend = page.locator(".legend-host button", { hasText: "SuperLU" });
  await expect(legend).toHaveCount(1);
  expect(strokes).toContain(story);
});

test("the x axis names a commit that is not a release, muted; the y axis keeps one precision", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await chart(page, FIRST_SCORE);
  const ticks = page.locator('.chart [data-mark="x-axis tick label"] text');
  const unreleased = ticks.filter({ hasText: /^[0-9a-f]{8}$/ });
  await expect(unreleased).toHaveCount(1);
  const muted = await page.evaluate(() =>
    getComputedStyle(document.documentElement).getPropertyValue("--muted").trim(),
  );
  await expect(unreleased).toHaveAttribute("fill", muted);
  const y = await page.locator('.chart [data-mark="y-axis tick label"] text').allTextContents();
  const decimals = new Set(y.map((t) => t.split(".")[1]?.length ?? 0));
  expect(decimals.size, y.join(" ")).toBe(1);
});

test("on a phone, fifteen releases keep smaller marker shapes, so lines differ by more than colour", async ({
  page,
}) => {
  const dots = page.locator('.chart [data-mark="dot"] path');
  const size = async () => (await dots.first().boundingBox())?.width ?? 0;
  await page.setViewportSize({ width: 1440, height: 900 });
  await chart(page, FIRST_SCORE);
  const wide = await size();
  expect(wide).toBeGreaterThan(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(size).toBeLessThan(wide);
  expect(await dots.count()).toBeGreaterThan(0);
});

test("on a phone the build id is the footer's own last row", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(MULTI);
  const build = await page.locator(".build-version").boundingBox();
  const links = await page
    .locator(".site-footer nav a:not(.build-version)")
    .evaluateAll((as) => as.map((a) => a.getBoundingClientRect().bottom));
  expect(build?.y ?? 0).toBeGreaterThanOrEqual(Math.max(...links));
  expect(build?.x).toBe(
    await page
      .locator(".site-footer a")
      .first()
      .evaluate((a) => a.getBoundingClientRect().x),
  );
});

test("the solver story's per-score saving sits with the install choice and names real ecoinvent", async ({ page }) => {
  await page.goto("stories/solver-choice/");
  const saving = page.locator(".install .saving");
  await expect(saving).toContainText("on real ecoinvent");
  await expect(saving).toContainText("saves about 3 s");
  // 3.66 s (SuperLU) less 0.66 s (conda-forge UMFPACK), in the chart below the box.
  await expect(page.locator(".bars").first()).toContainText("3.66 s");
  await expect(page.locator(".bars").first()).toContainText("0.66 s");
});

const LINK_PAGES = [
  "",
  "?page=explorer",
  "?page=compare",
  FIRST_SCORE,
  "findings/",
  "stories/solver-choice/",
  "about/",
];
for (const path of LINK_PAGES) {
  test(`links that share a name share a destination, and a lone "·" is hidden from screen readers, and link text keeps its spaces: /${path}`, async ({
    page,
  }) => {
    await page.goto(path);
    await page.locator("#main").waitFor();
    await page.waitForLoadState("networkidle");
    const { glued, clashes, separators } = await page.evaluate(() => {
      // A link in a table cell or a nav takes its context from there. A destination is the whole href,
      // query and hash included, less this site's origin; the name leaves out aria-hidden text.
      const byName = new Map<string, Set<string>>();
      for (const a of document.querySelectorAll<HTMLAnchorElement>("a[href]")) {
        if (a.closest('[aria-hidden="true"], [hidden], nav, td, th')) continue;
        const shown = a.cloneNode(true) as HTMLElement;
        for (const hidden of shown.querySelectorAll('[aria-hidden="true"]')) hidden.remove();
        const labelledBy = a.getAttribute("aria-labelledby");
        const name = (
          a.getAttribute("aria-label") ??
          (labelledBy && document.getElementById(labelledBy)?.textContent) ??
          shown.textContent ??
          ""
        )
          .replace(/\s+/g, " ")
          .trim();
        const to = a.href.startsWith(location.origin) ? a.href.slice(location.origin.length) : a.href;
        byName.set(name, (byName.get(name) ?? new Set()).add(to));
      }
      const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      const loose: string[] = [];
      for (let n = walk.nextNode(); n; n = walk.nextNode())
        if (n.textContent?.trim() === "·" && !n.parentElement?.closest('[aria-hidden="true"]'))
          loose.push(n.parentElement?.outerHTML.slice(0, 120) ?? "");
      // Svelte drops the space at either end of an element: screen-reader text must not run into the link's words.
      const glued = [...document.querySelectorAll<HTMLElement>("a .sr")]
        .filter((s) => {
          const a = s.closest("a") as HTMLAnchorElement;
          const text = s.textContent ?? "";
          const before = document.createRange();
          before.setStart(a, 0);
          before.setEndBefore(s);
          const after = document.createRange();
          after.setStartAfter(s);
          after.setEnd(a, a.childNodes.length);
          const [b, f] = [before.toString(), after.toString()];
          return (b && !/\s$/.test(b) && !/^[\s,.:;]/.test(text)) || (f.trim() && !/^\s/.test(f) && !/\s$/.test(text));
        })
        .map((s) => s.closest("a")?.textContent ?? "");
      return {
        glued,
        clashes: [...byName]
          .filter(([, hrefs]) => hrefs.size > 1)
          .map(([name, hrefs]) => `${name}: ${[...hrefs].join(", ")}`),
        separators: loose,
      };
    });
    expect(glued).toEqual([]);
    expect(clashes).toEqual([]);
    expect(separators).toEqual([]);
  });
}

test("a static page's scroll region takes keyboard focus only while it has something to scroll", async ({ page }) => {
  const focusable = () => page.locator('[role="region"][tabindex="0"]');
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("stories/solver-choice/");
  await expect(page.getByRole("region", { name: "Which solver to install" })).toBeVisible();
  await expect(focusable()).toHaveCount(0);
  await page.setViewportSize({ width: 320, height: 800 });
  await expect(focusable()).toHaveCount(1);
});
