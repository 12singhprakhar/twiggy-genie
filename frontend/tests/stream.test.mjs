import { test } from "node:test";
import assert from "node:assert/strict";
import { readEvents } from "../src/stream.ts";
const encode = new TextEncoder();
function input(text, split = true) {
  return new ReadableStream({
    start(c) {
      const bytes = encode.encode(text);
      if (split) for (const b of bytes) c.enqueue(Uint8Array.of(b));
      else c.enqueue(bytes);
      c.close();
    },
  });
}
const end = 'event: done\r\ndata: {"type":"done"}\r\n\r\n';
test("handles split UTF-8, comments, CRLF and multiple frames", async () => {
  const seen = [];
  await readEvents(
    input(
      ': heartbeat\n\nevent: text_delta\r\ndata: {"type":"text_delta","text":"₹300"}\r\n\r\n' +
        end,
    ),
    (e) => seen.push(e),
  );
  assert.deepEqual(seen, [
    { type: "text_delta", text: "₹300" },
    { type: "done" },
  ]);
});
test("stops at the first completed stream", async () => {
  let n = 0;
  await readEvents(input(end + end, false), () => n++);
  assert.equal(n, 1);
});
test("reports lost connection instead of assuming success", async () => {
  await assert.rejects(
    readEvents(input('data: {"type":"done"}'), () => {}),
    /interrupted/,
  );
});
test("does not execute malformed data", async () => {
  await assert.rejects(
    readEvents(input("data: nope\n\n"), () => assert.fail()),
    SyntaxError,
  );
});
