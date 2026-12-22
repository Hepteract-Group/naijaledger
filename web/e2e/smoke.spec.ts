import { expect, test, type Page } from "@playwright/test";

const ENGINE_DOWN = /Could not reach the API|make dev-engine/i;

async function assertNoFalseEngineDown(page: Page): Promise<void> {
  await expect(page.getByText(ENGINE_DOWN)).toHaveCount(0);
}

async function collectApiFailures(page: Page): Promise<string[]> {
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
  return failures;
}

test.describe("Release 0.1 interactive smoke", () => {
  test("landing, Explore Contracts, drill-down, Graph, Map, Stories", async ({
    page,
  }) => {
    const apiFailures = await collectApiFailures(page);

    await page.goto("/");
    await expect(page.getByText("NaijaLedger").first()).toBeVisible();
    await expect(
      page.getByRole("heading", { name: /The money is ours/i }),
    ).toBeVisible();
    await expect(page.getByRole("link", { name: "Enter the ledger" })).toBeVisible();

    await page.getByRole("link", { name: "Enter the ledger" }).click();
    await expect(page).toHaveURL(/\/explore/);
    await assertNoFalseEngineDown(page);

    await page.getByRole("tab", { name: "Contracts" }).click();
    await expect(page).toHaveURL(/resource=tenders/);
    await expect(page.getByText("Loading contracts…")).toHaveCount(0);
    await assertNoFalseEngineDown(page);

    const firstTender = page
      .locator("table.explore-table tbody tr button.linkish")
      .first();
    const emptyCopy = page.getByText(/No contracts recorded yet|No contracts match/i);
    await expect(firstTender.or(emptyCopy.first())).toBeVisible();
    if (await firstTender.count()) {
      await firstTender.click();
      await expect(page).toHaveURL(/\/explore\/tenders\//);
      await assertNoFalseEngineDown(page);
      await expect(page.getByText(/Provenance/i).first()).toBeVisible();
    } else {
      await expect(emptyCopy.first()).toBeVisible();
    }

    for (const label of ["Graph", "Map", "Stories", "Sources"] as const) {
      await page
        .getByRole("navigation", { name: "Primary" })
        .getByRole("link", { name: label })
        .click();
      await assertNoFalseEngineDown(page);
    }

    const sourceLink = page.locator("a[href^='/sources/']").first();
    if (await sourceLink.count()) {
      await sourceLink.click();
      await assertNoFalseEngineDown(page);
    }

    await page.getByRole("button", { name: /Switch to (dark|light) theme/i }).click();

    await page.goto("/this/is/broken");
    await expect(page.getByRole("heading", { name: "This trail ends here" })).toBeVisible();

    expect(apiFailures, apiFailures.join("\n")).toEqual([]);
  });

  test("mobile menu reaches Explore", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await page.getByRole("button", { name: "Menu" }).click();
    await page
      .getByRole("navigation", { name: "Primary" })
      .getByRole("link", { name: "Explore" })
      .click();
    await expect(page).toHaveURL(/\/explore/);
    await assertNoFalseEngineDown(page);
  });
});
