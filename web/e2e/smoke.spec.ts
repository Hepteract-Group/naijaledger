import { expect, test, type Page } from "@playwright/test";

const ENGINE_DOWN = /Could not reach the API|make dev-engine/i;
const SOURCE_EMPTY = /No approved sources match/i;
const PROVENANCE_MISSING = "Provenance missing";
const PROVENANCE_UNAVAILABLE = "Provenance not available yet";

type PrimaryNavLabel = "Graph" | "Map" | "Stories" | "Sources";

const PRIMARY_NAV: Record<
  PrimaryNavLabel,
  { path: RegExp; heading: string; settled: RegExp }
> = {
  Graph: {
    path: /\/graph(?:\?|$)/,
    heading: "Who connects to whom",
    settled:
      /Live network of agencies|No stored connections match|labelled sample|Search could not look|Several archive records match/i,
  },
  Map: {
    path: /\/map(?:\?|$)/,
    heading: "Where the money lands",
    settled:
      /Live map ·|Sources are registered|no archive value yet|Guided sample map|no open questions|no contract value/i,
  },
  Stories: {
    path: /\/stories(?:\?|$)/,
    heading: "Stories",
    settled:
      /Published narratives from the public API|No published stories yet|Stories could not load/i,
  },
  Sources: {
    path: /\/sources(?:\?|$)/,
    heading: "Sources",
    settled:
      /No approved sources match|Could not reach the API|Too many requests|The API hit a server error|The API could not complete/i,
  },
};

async function assertNoFalseEngineDown(page: Page): Promise<void> {
  await expect(page.getByText(ENGINE_DOWN)).toHaveCount(0);
}

async function collectSmokeFailures(page: Page): Promise<string[]> {
  const failures: string[] = [];
  page.on("response", (response) => {
    const url = response.url();
    if (!url.includes("/api/")) {
      return;
    }
    const status = response.status();
    if (status === 429 || status >= 500) {
      failures.push(`${status} ${url}`);
    }
  });
  page.on("requestfailed", (request) => {
    const url = request.url();
    if (!url.includes("/api/")) {
      return;
    }
    const errorText = request.failure()?.errorText ?? "unknown";
    // SPA navigation cancels in-flight fetches; those are not product failures.
    if (/aborted|ERR_ABORTED|NS_BINDING_ABORTED/i.test(errorText)) {
      return;
    }
    failures.push(`requestfailed ${url} ${errorText}`);
  });
  page.on("pageerror", (error) => {
    failures.push(`pageerror ${error.message}`);
  });
  return failures;
}

async function waitForExploreReady(page: Page): Promise<void> {
  await expect(page.getByRole("heading", { name: "Follow a trail" })).toBeVisible();
}

async function waitForContractsReady(page: Page): Promise<void> {
  await waitForExploreReady(page);
  await expect(page.getByText("Loading contracts…")).toHaveCount(0);
  const firstTender = page.locator("table.explore-table tbody tr button.linkish").first();
  const emptyCopy = page.getByText(/No contracts recorded yet|No contracts match/i);
  await expect(firstTender.or(emptyCopy.first())).toBeVisible();
}

async function waitForPrimaryPageReady(page: Page, label: PrimaryNavLabel): Promise<void> {
  const dest = PRIMARY_NAV[label];
  await expect(page).toHaveURL(dest.path);
  await expect(page.getByRole("heading", { name: dest.heading })).toBeVisible();
  if (label === "Sources") {
    const sourceLink = page.locator("a[href^='/sources/']").first();
    await expect(sourceLink.or(page.getByText(dest.settled)).first()).toBeVisible();
    return;
  }
  await expect(page.getByText(dest.settled).first()).toBeVisible();
}

async function waitForProvenanceSettled(page: Page): Promise<void> {
  const strip = page.locator("section.provenance-strip");
  await expect(strip).toBeVisible();
  await expect(
    strip
      .locator(".provenance-strip__body")
      .or(strip.getByText(PROVENANCE_MISSING))
      .or(strip.getByText(PROVENANCE_UNAVAILABLE))
      .first(),
  ).toBeVisible();
  await expect(strip.getByText("Loading provenance…")).toHaveCount(0);
}

test.describe("Release 0.1 interactive smoke", () => {
  test("landing, Explore Contracts, drill-down, Graph, Map, Stories", async ({
    page,
  }) => {
    const smokeFailures = await collectSmokeFailures(page);

    await page.goto("/");
    await expect(page.getByText("NaijaLedger").first()).toBeVisible();
    await expect(
      page.getByRole("heading", { name: /The money is ours/i }),
    ).toBeVisible();
    await expect(page.getByRole("link", { name: "Enter the ledger" })).toBeVisible();

    await page.getByRole("link", { name: "Enter the ledger" }).click();
    await expect(page).toHaveURL(/\/explore/);
    await waitForExploreReady(page);
    await assertNoFalseEngineDown(page);

    await page.getByRole("tab", { name: "Contracts" }).click();
    await expect(page).toHaveURL(/resource=tenders/);
    await waitForContractsReady(page);
    await assertNoFalseEngineDown(page);

    const firstTender = page
      .locator("table.explore-table tbody tr button.linkish")
      .first();
    const emptyCopy = page.getByText(/No contracts recorded yet|No contracts match/i);
    if (await firstTender.count()) {
      await firstTender.click();
      await expect(page).toHaveURL(/\/explore\/tenders\//);
      await expect(page.getByText("Loading contract…")).toHaveCount(0);
      await waitForProvenanceSettled(page);
      await assertNoFalseEngineDown(page);
    } else {
      await expect(emptyCopy.first()).toBeVisible();
    }

    for (const label of ["Graph", "Map", "Stories", "Sources"] as const) {
      await page
        .getByRole("navigation", { name: "Primary" })
        .getByRole("link", { name: label })
        .click();
      await waitForPrimaryPageReady(page, label);
      await assertNoFalseEngineDown(page);
    }

    const sourceLink = page.locator("a[href^='/sources/']").first();
    const emptySources = page.getByText(SOURCE_EMPTY);
    await expect(sourceLink.or(emptySources)).toBeVisible();
    if (await sourceLink.count()) {
      await sourceLink.click();
      await expect(page).toHaveURL(/\/sources\/[^/?#]+/);
      await expect(page.getByText("Loading source…")).toHaveCount(0);
      await expect(page.locator("h1.page__title")).toBeVisible();
      await assertNoFalseEngineDown(page);
    } else {
      await expect(emptySources).toBeVisible();
    }

    await page.getByRole("button", { name: /Switch to (dark|light) theme/i }).click();

    await page.goto("/this/is/broken");
    await expect(page.getByRole("heading", { name: "This trail ends here" })).toBeVisible();

    await page.goto("/stories/this-story-is-not-in-the-archive");
    await expect(page.getByRole("heading", { name: "Story not found" })).toBeVisible();
    await assertNoFalseEngineDown(page);

    await page.goto("/sources/00000000-0000-0000-0000-000000000000");
    await expect(page.getByRole("heading", { name: "Source not found" })).toBeVisible();
    await assertNoFalseEngineDown(page);

    expect(smokeFailures, smokeFailures.join("\n")).toEqual([]);
  });

  test("mobile menu reaches Explore", async ({ page }) => {
    const smokeFailures = await collectSmokeFailures(page);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await page.getByRole("button", { name: "Menu" }).click();
    await page
      .getByRole("navigation", { name: "Primary" })
      .getByRole("link", { name: "Explore" })
      .click();
    await expect(page).toHaveURL(/\/explore/);
    await waitForExploreReady(page);
    await assertNoFalseEngineDown(page);
    expect(smokeFailures, smokeFailures.join("\n")).toEqual([]);
  });
});
