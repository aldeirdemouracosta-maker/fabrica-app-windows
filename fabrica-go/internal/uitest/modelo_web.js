// Teste de tela de site com Playwright Test: tests/tela.spec.js
// Rodar: npx playwright test   (instalar: npm i -D @playwright/test && npx playwright install)
const { test, expect } = require("@playwright/test");

const URL = process.env.SITE_URL || "http://localhost:3000"; // ajuste

test("botão Entrar mostra a mensagem", async ({ page }) => {
  await page.goto(URL);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByText("Entrou!")).toBeVisible();
});

test("todos os botões respondem sem erro", async ({ page }) => {
  const erros = [];
  page.on("pageerror", (e) => erros.push(e.message));
  await page.goto(URL);
  for (const b of await page.getByRole("button").all()) {
    if (await b.isEnabled()) await b.click();
  }
  expect(erros).toEqual([]);
});
