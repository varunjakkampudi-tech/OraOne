/**
 * Contract tests for the OpenRouter stub: the exact shapes the backend's
 * provider code consumes (openai SDK chat + embeddings HTTP), plus the
 * grounding property the journey relies on — the answer is a verbatim
 * context sentence, and the question embeds closer to its document than to
 * an unrelated one.
 *
 * Run: node --test e2e/support/openrouter-stub.test.mjs
 */
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { createStubServer, embedText } from "./openrouter-stub.mjs";

const FACT = "Sunday delivery runs from 9 in the morning to 1 in the afternoon.";
let server;
let base;

before(async () => {
  server = createStubServer();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  base = `http://127.0.0.1:${server.address().port}/v1`;
});

after(() => server.close());

async function post(path, body) {
  const response = await fetch(`${base}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer ci-stub-key" },
    body: JSON.stringify(body),
  });
  assert.equal(response.status, 200, `${path} must answer 200`);
  return response;
}

test("health endpoint answers for CI readiness waits", async () => {
  const response = await fetch(`${base}/health`);
  assert.equal(response.status, 200);
  assert.equal((await response.json()).status, "ok");
});

test("chat answers verbatim from the system CONTEXT block", async () => {
  const response = await post("/chat/completions", {
    model: "google/gemini-2.5-flash",
    messages: [
      {
        role: "system",
        content:
          "You are Journey assistant, an AI assistant.\n\n" +
          "Use the following CONTEXT from the knowledge base to answer the question.\n\n" +
          `CONTEXT:\n[1] (Source: journey-facts.txt)\nDelivery information. ${FACT}`,
      },
      { role: "user", content: "Do you deliver on Sunday, and when?" },
    ],
  });
  const body = await response.json();
  assert.equal(body.choices[0].message.content, FACT);
  assert.equal(body.choices[0].finish_reason, "stop");
  assert.ok(body.usage.total_tokens > 0);
});

test("chat without context refuses instead of inventing", async () => {
  const response = await post("/chat/completions", {
    model: "google/gemini-2.5-flash",
    messages: [
      { role: "system", content: "You are an AI assistant." },
      { role: "user", content: "When do you deliver on Sunday?" },
    ],
  });
  const body = await response.json();
  assert.match(body.choices[0].message.content, /don't have that information/);
});

test("streaming chat emits SSE chunks ending in [DONE]", async () => {
  const response = await post("/chat/completions", {
    model: "google/gemini-2.5-flash",
    stream: true,
    messages: [
      { role: "system", content: `CONTEXT:\n[1] (Source: journey-facts.txt)\n${FACT}` },
      { role: "user", content: "When do you deliver on Sunday?" },
    ],
  });
  const text = await response.text();
  assert.match(text, /data: \[DONE\]/);
  const pieces = text
    .split("\n")
    .filter((line) => line.startsWith("data: {"))
    .map((line) => JSON.parse(line.slice(6)).choices[0].delta.content ?? "");
  assert.equal(pieces.join("").trim(), FACT);
});

test("embeddings match the requested dimension and rank the right document first", async () => {
  const response = await post("/embeddings", {
    model: "openai/text-embedding-3-small",
    dimensions: 1024,
    input: [`Delivery information. ${FACT}`, "Our office chairs come in blue and grey."],
  });
  const body = await response.json();
  assert.equal(body.data.length, 2);
  assert.equal(body.data[0].embedding.length, 1024);
  assert.equal(body.data[0].index, 0);

  const cosine = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);
  const question = embedText("When do you deliver on Sunday?", 1024);
  assert.ok(
    cosine(question, body.data[0].embedding) > cosine(question, body.data[1].embedding),
    "question must embed closer to the delivery document",
  );
});
