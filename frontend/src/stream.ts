import type { StreamEvent } from "./types";
export async function readEvents(
  body: ReadableStream<Uint8Array>,
  receive: (event: StreamEvent) => void,
) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done)
        throw Error(
          "Stream interrupted. Check your cart and orders before trying again.",
        );
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop()!;
      for (const frame of frames) {
        const data = frame
          .split(/\r?\n/)
          .filter((x) => x.startsWith("data:"))
          .map((x) => x.slice(5).trimStart())
          .join("\n");
        if (!data) continue;
        const event = JSON.parse(data) as StreamEvent;
        receive(event);
        if (event.type === "done") return;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
}
