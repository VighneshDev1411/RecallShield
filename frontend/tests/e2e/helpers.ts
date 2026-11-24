import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "@playwright/test";

function readEnv(): Record<string, string> {
  const values: Record<string, string> = {};
  try {
    for (const line of readFileSync(join(process.cwd(), "..", ".env"), "utf8").split("\n")) {
      const index = line.indexOf("=");
      if (index > 0) values[line.slice(0, index).trim()] = line.slice(index + 1).trim();
    }
  } catch {
    return values;
  }
  return values;
}

const env = readEnv();

export const DEMO = {
  email: process.env.DEMO_USER_EMAIL ?? env.DEMO_USER_EMAIL ?? "demo@recallshield.local",
  password: process.env.DEMO_USER_PASSWORD ?? env.DEMO_USER_PASSWORD ?? "",
};

export async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(DEMO.email);
  await page.getByLabel("Password").fill(DEMO.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/inventory");
}

export function officialImagePath(): string {
  const root = join(process.cwd(), "..", "data", "images");
  for (const folder of readdirSync(root).sort()) {
    const path = join(root, folder);
    if (!statSync(path).isDirectory()) continue;
    const file = readdirSync(path).find((name) => /\.(jpe?g|png|webp)$/i.test(name));
    if (file) return join(path, file);
  }
  throw new Error("No cached official images; run make ingest first");
}
