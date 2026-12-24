import { expect, test } from "vitest";

import { readEvents } from "./api";

test("events survive being split at every byte, even inside ₹", async () => {
  const text =
    'event: text\ndata: {"text":"₹300 हाँ\\n\\nok"}\n\nevent: done\ndata: {"seconds":1}\n\n';
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const byte of new TextEncoder().encode(text)) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
  const seen = [];
  for await (const event of readEvents(body)) seen.push(event);
  expect(seen).toEqual([
    { type: "text", data: { text: "₹300 हाँ\n\nok" } },
    { type: "done", data: { seconds: 1 } },
  ]);
});
