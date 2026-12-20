import type { FormEvent, RefObject } from "react";
import { Loader2, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { INPUT_CLASS } from "./studio-assistant-shared";
import { FALLBACK_REPLY_NOTICE, type ChatTurn } from "./studio-shared";
import { CitationList, Notice } from "./studio-ui";

export function AssistantTestChat({
  messages,
  thinking,
  chatError,
  input,
  setInput,
  onSend,
  endRef,
}: {
  messages: ChatTurn[];
  thinking: boolean;
  chatError: string;
  input: string;
  setInput: (value: string) => void;
  onSend: (event: FormEvent) => void;
  endRef: RefObject<HTMLDivElement | null>;
}) {
  return (
    <section
      className="flex min-h-[28rem] flex-col rounded-xl border border-border bg-card p-5 shadow-sm"
      aria-label="Test your assistant"
    >
      <h2 className="text-xl font-semibold">Test your assistant</h2>
      <p className="text-sm text-muted-foreground">
        Uses your saved settings. Save changes before testing.
      </p>
      <div className="mt-3 flex-1 space-y-3 overflow-y-auto" aria-live="polite">
        {messages.length === 0 && (
          <p className="text-sm text-muted-foreground">Ask something a customer might ask.</p>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            className={`max-w-[85%] whitespace-pre-wrap rounded-lg px-3 py-2 ${m.role === "user" ? "ml-auto bg-primary text-primary-foreground" : "bg-muted"}`}
          >
            {m.content}
            {m.generated === false && (
              <p className="mt-1 text-xs text-muted-foreground">{FALLBACK_REPLY_NOTICE}</p>
            )}
            {m.citations && <CitationList citations={m.citations} />}
          </div>
        ))}
        {thinking && (
          <p className="flex items-center gap-2 text-sm" role="status">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            Thinking…
          </p>
        )}
        <div ref={endRef} />
      </div>
      {chatError && <Notice kind="error">{chatError}</Notice>}
      <form onSubmit={onSend} className="mt-3 flex gap-2">
        <label htmlFor="chat-in" className="sr-only">
          Message
        </label>
        <input
          id="chat-in"
          className={`${INPUT_CLASS} min-w-0 flex-1`}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Type a message"
        />
        <Button type="submit" disabled={thinking || !input.trim()} aria-label="Send">
          <Send aria-hidden="true" />
        </Button>
      </form>
    </section>
  );
}
