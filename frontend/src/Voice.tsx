import { useEffect, useRef, useState } from "react";
import { Mic, Square, Volume2, VolumeX } from "lucide-react";
import type { Message } from "./types";

interface Recognition {
  lang: string;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: (event: {
    results: ArrayLike<{ 0: { transcript: string } }>;
  }) => void;
  onerror: (event: { error: string }) => void;
  onend: () => void;
}

type Recognizer = new () => Recognition;
const browser = window as Window & {
  SpeechRecognition?: Recognizer;
  webkitSpeechRecognition?: Recognizer;
};
const Recognize = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;

export function Voice({
  busy,
  streaming,
  messages,
  draft,
  change,
  listening,
  listen,
}: {
  busy: boolean;
  streaming: boolean;
  messages: Message[];
  draft: string;
  change: (text: string) => void;
  listening: boolean;
  listen: (value: boolean) => void;
}) {
  const active = useRef<Recognition | null>(null);
  const [status, notify] = useState("");
  const [lang, language] = useState("en-IN");
  const [spoken, toggle] = useState(false);
  const wasStreaming = useRef(false);
  const speech = window.speechSynthesis;

  useEffect(
    () => () => {
      const live = active.current;
      active.current = null;
      live?.abort();
      speech?.cancel();
      listen(false);
    },
    [speech, listen],
  );

  useEffect(() => {
    const completed = wasStreaming.current && !streaming;
    wasStreaming.current = streaming;
    const last = messages.at(-1);
    if (
      !spoken ||
      !speech ||
      !completed ||
      last?.role !== "assistant" ||
      !last.text
    )
      return;
    speech.cancel();
    const utterance = new SpeechSynthesisUtterance(last.text);
    utterance.lang = lang;
    utterance.onerror = (e) => {
      if (!["interrupted", "canceled"].includes(e.error))
        notify("Couldn't play this reply. Read it in chat.");
    };
    speech.speak(utterance);
  }, [messages, streaming, spoken, speech, lang]);

  function record() {
    if (!Recognize || busy) return;
    if (active.current) {
      active.current.stop();
      return;
    }
    try {
      speech?.cancel();
      const session = new Recognize();
      active.current = session;
      session.lang = lang;
      let received = false;
      session.onresult = (event) => {
        if (active.current !== session) return;
        const words = Array.from(event.results, (r) => r[0].transcript)
          .join(" ")
          .trim();
        if (!words) return;
        received = true;
        const text = [draft.trim(), words].filter(Boolean).join(" ");
        if (text.length > 1500) {
          notify("Transcript too long. Try a shorter phrase.");
          return;
        }
        change(text);
        notify("Review the transcript, then press Send.");
      };
      session.onerror = ({ error }) => {
        if (active.current !== session) return;
        active.current = null;
        listen(false);
        notify(
          ["not-allowed", "service-not-allowed"].includes(error)
            ? "Microphone blocked. Allow access in browser settings or type instead."
            : "Couldn't hear you. Try again or type instead.",
        );
      };
      session.onend = () => {
        if (active.current !== session) return;
        active.current = null;
        listen(false);
        if (!received) notify("Listening stopped. Try again or type instead.");
      };
      notify("");
      listen(true);
      session.start();
    } catch {
      active.current = null;
      listen(false);
      notify("Voice unavailable. Check microphone access or type instead.");
    }
  }

  return (
    <div className="voice">
      {Recognize ? (
        <button
          type="button"
          disabled={busy && !listening}
          aria-pressed={listening}
          onClick={record}
        >
          {listening ? <Square size={15} /> : <Mic size={15} />}
          {listening ? "Stop listening" : "Dictate"}
        </button>
      ) : (
        <span>Voice input unavailable. Type below.</span>
      )}
      {(Recognize || speech) && (
        <select
          aria-label="Speech language"
          value={lang}
          disabled={listening}
          onChange={(e) => language(e.target.value)}
        >
          <option value="en-IN">English (India)</option>
          <option value="hi-IN">हिन्दी</option>
        </select>
      )}
      {speech && (
        <button
          type="button"
          aria-pressed={spoken}
          onClick={() => {
            speech.cancel();
            toggle(!spoken);
          }}
        >
          {spoken ? <Volume2 size={15} /> : <VolumeX size={15} />}Read aloud
        </button>
      )}
      <span role="status">{listening ? "Listening…" : status}</span>
    </div>
  );
}
