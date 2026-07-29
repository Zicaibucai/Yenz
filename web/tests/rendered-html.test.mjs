import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function render() {
  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  const { default: worker } = await import(workerUrl.href);

  return worker.fetch(
    new Request("http://localhost/", {
      headers: { accept: "text/html" },
    }),
    {
      ASSETS: {
        fetch: async () => new Response("Not found", { status: 404 }),
      },
    },
    {
      waitUntil() {},
      passThroughOnException() {},
    },
  );
}

test("server-renders the Yenz Studio application shell", async () => {
  const response = await render();
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);

  const html = await response.text();
  assert.match(html, /<html[^>]*lang="zh-CN"/i);
  assert.match(html, /Yenz Studio/);
  assert.match(html, /企业流程版本控制与治理/);
  assert.doesNotMatch(html, /Your site is taking shape/);
});

test("keeps the product entry point and metadata wired", async () => {
  const [css, page, layout, packageJson] = await Promise.all([
    readFile(new URL("../app/globals.css", import.meta.url), "utf8"),
    readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
    readFile(new URL("../app/layout.tsx", import.meta.url), "utf8"),
    readFile(new URL("../package.json", import.meta.url), "utf8"),
  ]);

  assert.match(page, /<YenzApp \/>/);
  assert.match(layout, /Yenz Studio — 企业流程版本控制与治理/);
  assert.match(packageJson, /"@xyflow\/react"/);
  assert.match(packageJson, /"zustand"/);
  assert.match(packageJson, /"@monaco-editor\/react"/);
  assert.match(css, /\.editor-layout/);
  assert.match(css, /\.published-page/);
  assert.match(css, /prefers-reduced-motion:\s*reduce/);
});
