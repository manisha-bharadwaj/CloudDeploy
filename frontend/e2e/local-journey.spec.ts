import { expect, test } from "@playwright/test";

test("CloudDeploy redesigned SaaS UI journey & responsive checks", async ({
  page,
}) => {
  const unique = Date.now().toString(36);
  const email = `ui-${unique}@example.com`;
  const password = "correct-horse-battery-staple";
  const projectName = `UI Demo ${unique}`;
  const secretValue = `pw-secret-${unique}`;

  // Auth page at desktop width
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await expect(page.getByText("Backend connected")).toBeVisible({
    timeout: 15_000,
  });

  // Register account
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.locator("#register-email").fill(email);
  await page.locator("#register-password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(
    page.getByRole("heading", { name: "Projects", exact: true }),
  ).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText("Total projects")).toBeVisible();
  await expect(page.getByText("Active deployments")).toBeVisible();
  await expect(page.getByText("Successful builds")).toBeVisible();
  await expect(page.getByText("Failed deployments")).toBeVisible();

  // Create a project and verify search filtering
  await page.getByRole("button", { name: "New project" }).first().click();
  await page.locator("#project-name").fill(projectName);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page.getByText(projectName)).toBeVisible({ timeout: 15_000 });

  await page.getByLabel("Search projects").fill("no-such-project-xyz");
  await expect(page.getByText(/No projects match/)).toBeVisible();
  await page.getByLabel("Search projects").fill("");
  await expect(page.getByText(projectName)).toBeVisible();

  // Responsive overflow checks on Projects dashboard
  for (const vp of [
    { width: 1440, height: 900 },
    { width: 768, height: 1024 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(vp);
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(hasOverflow, `Horizontal overflow at ${vp.width}x${vp.height}`).toBe(
      false,
    );
  }

  // Open project detail at desktop width and navigate tabs
  await page.setViewportSize({ width: 1440, height: 900 });
  const row = page.locator("tr", { hasText: projectName });
  await row.getByRole("button", { name: "Open" }).click();
  await expect(
    page.getByRole("heading", { name: projectName, exact: true }),
  ).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText("Deployment history")).toBeVisible();

  await page.getByRole("button", { name: "Builds", exact: true }).click();
  await expect(page.getByText("Upload source archive")).toBeVisible();

  await page
    .getByRole("button", { name: "Environments & Variables", exact: true })
    .click();
  await page.locator("#environment-name").selectOption("production");
  await page.getByRole("button", { name: "Add environment" }).click();
  await expect(
    page.getByText('Environment "production" created.'),
  ).toBeVisible();

  // Configure encrypted secret variable and verify masking
  await page.locator("#env-var-key").fill("APP_SECRET");
  await page.locator("#env-var-value").fill(secretValue);
  await page.getByRole("button", { name: "Add variable" }).click();
  await expect(page.getByText("APP_SECRET", { exact: true })).toBeVisible();
  await expect(page.getByText("••••••••")).toBeVisible();
  await expect(page.getByText(secretValue)).toHaveCount(0);

  // Check tablet & mobile overflow inside Project Detail
  for (const vp of [
    { width: 768, height: 1024 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(vp);
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(
      hasOverflow,
      `Project detail overflow at ${vp.width}x${vp.height}`,
    ).toBe(false);
  }

  // Open Account Settings via compact user menu and verify audit logs
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "User menu" }).click();
  await page.getByRole("menuitem", { name: "Account settings" }).click();
  await expect(
    page.getByRole("heading", { name: "Account settings", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", {
      name: "Recent security activity",
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByText("env_var.created")).toBeVisible();
  await expect(page.getByText(secretValue)).toHaveCount(0);

  // Clean up test project
  await page.getByRole("button", { name: "Projects", exact: true }).click();
  page.once("dialog", (dialog) => void dialog.accept());
  await page
    .locator("tr", { hasText: projectName })
    .getByRole("button", { name: "Delete" })
    .click();
  await expect(page.getByText(projectName)).toHaveCount(0);
});
