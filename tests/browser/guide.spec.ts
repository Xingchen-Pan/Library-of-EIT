import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

async function centerOfChanges(page: Page, before: Buffer, after: Buffer) {
  return page.evaluate(
    async ({ beforeUrl, afterUrl }) => {
      async function loadBitmap(url: string) {
        return createImageBitmap(await (await fetch(url)).blob());
      }
      const [before, after] = await Promise.all([loadBitmap(beforeUrl), loadBitmap(afterUrl)]);
      const { width, height } = before;
      if (after.width !== width || after.height !== height) {
        throw new Error("The canvas dimensions changed between screenshots");
      }
      const context = new OffscreenCanvas(width, height).getContext("2d");
      if (!context) throw new Error("Could not read the canvas screenshots");
      const pixels = (bitmap: ImageBitmap) => {
        context.drawImage(bitmap, 0, 0);
        return new Uint32Array(context.getImageData(0, 0, width, height).data.buffer);
      };
      const initial = pixels(before);
      const selected = pixels(after);
      let count = 0;
      let x = 0;
      let y = 0;
      for (let index = 0; index < initial.length; index++) {
        if (initial[index] === selected[index]) continue;
        count++;
        x += (index % width) + 0.5;
        y += Math.floor(index / width) + 0.5;
      }
      return count ? { x: x / count, y: y / count } : null;
    },
    {
      beforeUrl: `data:image/png;base64,${before.toString("base64")}`,
      afterUrl: `data:image/png;base64,${after.toString("base64")}`,
    },
  );
}

test("find a copy, locate its shelf, then change floors", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "馆藏导览" })).toBeVisible();
  const search = page.getByRole("textbox", { name: "搜索书名或架号" });
  await search.fill("没有这本书");
  await expect(page.getByText("没有匹配的馆藏")).toBeVisible();
  await search.fill("计算机");
  await page.getByRole("button", { name: /计算机程序/ }).click();
  await expect(page.getByRole("button", { name: "3F", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByRole("button", { name: /3F-B02 计算机科学/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.getByRole("button", { name: "2F", exact: true }).click();
  await expect(page.getByText("选择书架以查看位置")).toBeVisible();
  await page.getByRole("button", { name: /2F-A03 人文与社会/ }).click();
  await expect(page.getByRole("button", { name: /2F-A03 人文与社会/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("catalog location highlights a shelf that can be picked in 3D and stays selected in 2D", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "查看三维模型" }).click();
  const canvas = page.locator("canvas");
  await expect(canvas).toBeVisible();
  const unselected = await canvas.screenshot({ scale: "css" });

  const firstCopy = page.getByRole("button", { name: /建筑：形式、空间和秩序/ });
  await firstCopy.click();
  await expect(page.locator(".selection")).toContainText("2F-A01");
  const firstHighlight = await canvas.screenshot({ scale: "css" });
  const position = await centerOfChanges(page, unselected, firstHighlight);
  if (!position) throw new Error("Locating 2F-A01 did not change the 3D canvas");

  await page.getByRole("button", { name: /设计心理学/ }).click();
  await expect(page.locator(".selection")).toContainText("2F-A02");
  expect(
    (await canvas.screenshot({ scale: "css" })).equals(firstHighlight),
    "Selecting a different shelf changes the 3D highlight",
  ).toBe(false);
  await firstCopy.click();
  expect(
    (await canvas.screenshot({ scale: "css" })).equals(firstHighlight),
    "Returning to the first shelf removes the second highlight",
  ).toBe(true);

  await page.getByRole("button", { name: "2F", exact: true }).click();
  await expect(page.locator(".selection")).toHaveText("选择书架以查看位置");
  expect(
    (await canvas.screenshot({ scale: "css" })).equals(unselected),
    "Clearing the selection restores the unhighlighted scene",
  ).toBe(true);
  const bounds = await canvas.boundingBox();
  if (!bounds) throw new Error("Canvas has no layout");
  if (!test.info().project.use.hasTouch) {
    const x = bounds.x + position.x;
    const y = bounds.y + position.y;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 24, y);
    await page.mouse.move(x, y);
    await page.mouse.up();
    await expect(page.locator(".selection")).toHaveText("选择书架以查看位置");
  }
  if (test.info().project.use.hasTouch) await canvas.tap({ position });
  else await canvas.click({ position });
  await expect(page.locator(".selection")).toContainText("2F-A01");
  await page.getByRole("button", { name: "查看平面图" }).click();
  await expect(page.locator("canvas")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /2F-A01 建筑与空间/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("WebGL failure preserves interactive floor selection", async ({ page }) => {
  await page.addInitScript(() => {
    const getContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (
      this: HTMLCanvasElement,
      type: string,
      ...args: unknown[]
    ) {
      return type.startsWith("webgl") ? null : Reflect.apply(getContext, this, [type, ...args]);
    } as typeof getContext;
  });
  await page.goto("/");
  await page.getByRole("button", { name: "查看三维模型" }).click();
  await expect(page.getByText("三维视图不可用，已显示平面图。")).toBeVisible();
  await page.getByRole("button", { name: /2F-A03 人文与社会/ }).click();
  await expect(page.getByRole("button", { name: /2F-A03 人文与社会/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("losing the initialized WebGL context falls back to an interactive floor plan", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "查看三维模型" }).click();
  const canvas = page.locator("canvas");
  await expect(canvas).toBeVisible();
  await canvas.evaluate((element: HTMLCanvasElement) => {
    const extension = element.getContext("webgl2")?.getExtension("WEBGL_lose_context");
    if (!extension) throw new Error("WEBGL_lose_context is unavailable");
    extension.loseContext();
  });
  await expect(page.getByText("三维视图不可用，已显示平面图。")).toBeVisible();
  const shelf = page.getByRole("button", { name: /2F-A03 人文与社会/ });
  await shelf.click();
  await expect(shelf).toHaveAttribute("aria-pressed", "true");
});

test("invalid catalog can be retried without refetching on selection", async ({ page }) => {
  let requests = 0;
  await page.route("**/data/catalog.json", async (route) => {
    requests++;
    if (requests === 1) await route.fulfill({ json: [{ title: "无架号" }] });
    else await route.continue();
  });
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("馆藏加载失败");
  await page.getByRole("button", { name: "重试" }).click();
  await page.getByRole("button", { name: /设计心理学/ }).click();
  await expect(page.getByRole("button", { name: /2F-A02 艺术与设计/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(requests).toBe(2);
});

test("an unmapped shelf stays visible in the catalog with its location action disabled", async ({
  page,
}) => {
  await page.route("**/data/catalog.json", (route) =>
    route.fulfill({ json: [{ copy_id: "S009", title: "未知架号图书", shelf_id: "4F-Z99" }] }),
  );
  await page.goto("/");
  const entry = page.getByRole("button", { name: /未知架号图书 4F-Z99/ });
  await expect(entry).toBeVisible();
  await expect(entry).toBeDisabled();
});

test("failed 3D module download leaves the guide usable", async ({ page }) => {
  await page.route("**/assets/ModelView-*.js", (route) => route.abort());
  await page.goto("/");
  await page.getByRole("button", { name: "查看三维模型" }).click();
  await expect(page.getByRole("status")).toContainText("三维模块加载失败");
  await page.getByRole("button", { name: /设计心理学/ }).click();
  await expect(page.getByRole("button", { name: /2F-A02 艺术与设计/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});
