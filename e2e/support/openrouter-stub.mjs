/**
 * Deterministic OpenRouter stub for the real-backend journey (CI only).
 *
 * The backend talks to OpenRouter through two OpenAI-compatible endpoints:
 * chat completions (the `openai` SDK) and embeddings (plain HTTP). Pointing
 * OPENROUTER_BASE_URL at this stub lets the whole journey run with a fake
 * key and no network egress, while still exercising the real provider code:
 *
 *   OPENROUTER_API_KEY=ci-stub-key \
 *   OPENROUTER_BASE_URL=http://127.0.0.1:4010/v1
 *
 * Behaviour is deliberately extractive, never inventive:
 * - Embeddings hash word tokens plus their character trigrams (the token
 *   hashing mirrors the backend's HashingEmbeddings fallback in
 *   backend/app/providers/embeddings.py; trigrams make "deliver" land near
 *   "delivery"), so a question and a document that share words land near
 *   each other in pgvector cosine search.
 * - Chat answers with the single context sentence that best overlaps the
 *   question, copied verbatim from the CONTEXT block the backend assembled.
 *   Verbatim text passes the backend grounding check, and the journey can
 *   assert the uploaded fact came back with its citation. With no context
 *   it says it does not have the information instead of making facts up.
 *
 * Run:  node e2e/support/openrouter-stub.mjs   (OPENROUTER_STUB_PORT, default 4010)
 * Test: node --test e2e/support/openrouter-stub.test.mjs
 */
import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

const DEFAULT_DIM = 1024;

function tokens(text) {
  return (
    String(text ?? "")
      .toLowerCase()
      .match(/[a-z0-9]{2,}/g) ?? []
  );
}

/**
 * Token hashing as in backend HashingEmbeddings._vector, plus character
 * trigrams at half weight so morphological variants still match.
 */
export function embedText(text, dim = DEFAULT_DIM) {
  const vec = new Array(dim).fill(0);
  const add = (feature, weight) => {
    const digest = createHash("md5").update(feature, "utf-8").digest();
    const index = digest.readUInt32BE(0) % dim;
    vec[index] += (digest[4] & 1 ? 1 : -1) * weight;
  };
  for (const token of tokens(text)) {
    add(token, 1);
    const padded = `#${token}#`;
    for (let i = 0; i + 3 <= padded.length; i += 1) add(padded.slice(i, i + 3), 0.5);
  }
  const norm = Math.sqrt(vec.reduce((sum, value) => sum + value * value, 0));
  return norm > 0 ? vec.map((value) => value / norm) : vec;
}

/**
 * Pull the knowledge context out of the assembled prompt. The agent runtime
 * puts "CONTEXT:\n[1] (Source: file.txt)\n<chunk>" in the system message;
 * the RAG answer path puts "CONTEXT:\n<chunks>\n\nQUESTION: ..." in the user
 * message. Both shapes are handled; chunk source headers are dropped so the
 * answer is passage text only.
 */
export function extractContext(messages) {
  for (const message of messages) {
    const content = typeof message?.content === "string" ? message.content : "";
    const marker = content.lastIndexOf("CONTEXT:");
    if (marker === -1) continue;
    let context = content.slice(marker + "CONTEXT:".length);
    const questionAt = context.indexOf("\n\nQUESTION:");
    if (questionAt !== -1) context = context.slice(0, questionAt);
    return context.replace(/^\[\d+\] \(Source:.*\)$/gm, "").trim();
  }
  return "";
}

function lastUserText(messages) {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const message = messages[i];
    if (message?.role !== "user" || typeof message.content !== "string") continue;
    const questionAt = message.content.lastIndexOf("QUESTION:");
    return (questionAt === -1 ? message.content : message.content.slice(questionAt + 9)).trim();
  }
  return "";
}

const STOPWORDS = new Set(
  "the and for are but not you your with this that from have has had was were will would can could should may might its it's our ours they them their there these those what when where which who whom whose how why into over under about also just than then too very any all some such only own same does did done".split(
    " ",
  ),
);

function contentWords(text) {
  return new Set(tokens(text).filter((word) => !STOPWORDS.has(word)));
}

/** Best-overlapping context sentence, verbatim; "" when there is no context. */
export function answerFromContext(context, question) {
  const sentences = context
    .split(/(?<=[.!?])\s+|\n+/)
    .map((sentence) => sentence.trim())
    .filter((sentence) => /[a-z]/i.test(sentence));
  if (sentences.length === 0) return "";
  const wanted = contentWords(question);
  let best = sentences[0];
  let bestScore = -1;
  for (const sentence of sentences) {
    const words = contentWords(sentence);
    let score = 0;
    for (const word of wanted) {
      // Fold a trailing plural s so "deliver" matches "delivery" poorly but
      // "delivers" matches "deliver"; exact matches still dominate.
      if (words.has(word) || words.has(`${word}s`) || words.has(word.replace(/s$/, ""))) {
        score += 1;
      }
    }
    if (score > bestScore) {
      best = sentence;
      bestScore = score;
    }
  }
  return best;
}

export function chatAnswer(messages) {
  const system = messages
    .filter((message) => message?.role === "system")
    .map((message) => String(message.content ?? ""))
    .join("\n");
  const question = lastUserText(messages);
  // Conversation-title calls ask for a short title, not an answer.
  if (/generate a concise .* title/i.test(system)) {
    return question.split(/\s+/).slice(0, 6).join(" ") || "New Conversation";
  }
  const context = extractContext(messages);
  const grounded = context ? answerFromContext(context, question) : "";
  return grounded || "I don't have that information in the provided documents.";
}

function estimateTokens(text) {
  return Math.max(1, Math.ceil(String(text).length / 4));
}

function sendJson(response, status, body) {
  const payload = JSON.stringify(body);
  response.writeHead(status, { "Content-Type": "application/json" });
  response.end(payload);
}

async function readJson(request) {
  const chunks = [];
  for await (const chunk of request) chunks.push(chunk);
  const raw = Buffer.concat(chunks).toString("utf-8");
  return raw ? JSON.parse(raw) : {};
}

function handleChat(body, response) {
  const messages = Array.isArray(body.messages) ? body.messages : [];
  const model = typeof body.model === "string" && body.model ? body.model : "stub/model";
  const answer = chatAnswer(messages);
  const id = `chatcmpl-stub-${Date.now()}`;
  const created = Math.floor(Date.now() / 1000);

  if (body.stream) {
    response.writeHead(200, {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache",
      Connection: "keep-alive",
    });
    const pieces = answer.match(/\S+\s*/g) ?? [answer];
    for (const piece of pieces) {
      const chunk = {
        id,
        object: "chat.completion.chunk",
        created,
        model,
        choices: [{ index: 0, delta: { role: "assistant", content: piece }, finish_reason: null }],
      };
      response.write(`data: ${JSON.stringify(chunk)}\n\n`);
    }
    const done = {
      id,
      object: "chat.completion.chunk",
      created,
      model,
      choices: [{ index: 0, delta: {}, finish_reason: "stop" }],
    };
    response.write(`data: ${JSON.stringify(done)}\n\n`);
    response.end("data: [DONE]\n\n");
    return;
  }

  const promptTokens = messages.reduce(
    (sum, message) => sum + estimateTokens(message?.content ?? ""),
    0,
  );
  const completionTokens = estimateTokens(answer);
  sendJson(response, 200, {
    id,
    object: "chat.completion",
    created,
    model,
    choices: [
      {
        index: 0,
        message: { role: "assistant", content: answer },
        finish_reason: "stop",
      },
    ],
    usage: {
      prompt_tokens: promptTokens,
      completion_tokens: completionTokens,
      total_tokens: promptTokens + completionTokens,
    },
  });
}

function handleEmbeddings(body, response) {
  const inputs = Array.isArray(body.input) ? body.input : [body.input ?? ""];
  const dim =
    Number.isInteger(body.dimensions) && body.dimensions > 0 ? body.dimensions : DEFAULT_DIM;
  sendJson(response, 200, {
    object: "list",
    model: typeof body.model === "string" && body.model ? body.model : "stub/embeddings",
    data: inputs.map((input, index) => ({
      object: "embedding",
      index,
      embedding: embedText(typeof input === "string" ? input : " ", dim),
    })),
    usage: { prompt_tokens: inputs.length, total_tokens: inputs.length },
  });
}

export function createStubServer() {
  return createServer(async (request, response) => {
    try {
      const path = new URL(request.url ?? "/", "http://127.0.0.1").pathname;
      console.log(`openrouter-stub ${request.method} ${path}`);
      if (request.method === "GET" && (path === "/health" || path.endsWith("/health"))) {
        sendJson(response, 200, { status: "ok", stub: "openrouter" });
        return;
      }
      if (request.method === "POST" && path.endsWith("/chat/completions")) {
        handleChat(await readJson(request), response);
        return;
      }
      if (request.method === "POST" && path.endsWith("/embeddings")) {
        handleEmbeddings(await readJson(request), response);
        return;
      }
      sendJson(response, 404, {
        error: { message: `openrouter-stub: no route for ${request.method} ${path}` },
      });
    } catch (error) {
      sendJson(response, 400, {
        error: { message: `openrouter-stub: ${error instanceof Error ? error.message : error}` },
      });
    }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const port = Number(process.env["OPENROUTER_STUB_PORT"] ?? 4010);
  createStubServer().listen(port, "127.0.0.1", () => {
    console.log(`openrouter-stub listening on http://127.0.0.1:${port}/v1`);
  });
}
