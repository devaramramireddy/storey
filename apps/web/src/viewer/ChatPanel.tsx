import { useId, useRef, useState, type FormEvent } from "react";

interface Provenance {
  source_id: string;
  label: string;
  measures: string[];
  dimensions: string[];
  filters: string[];
  time_range?: string | null;
}

interface Answer {
  answer: string;
  status: "exploratory" | "refused";
  refusal_code?: string | null;
  provenance: Provenance[];
}

interface Message {
  id: number;
  role: "user" | "assistant";
  text: string;
  answer?: Answer;
}

function newSessionId(): string {
  return globalThis.crypto?.randomUUID?.() ?? "0190a000-0000-7000-8000-000000000001";
}

export default function ChatPanel({
  apiBaseUrl,
  slug,
  getToken,
}: {
  apiBaseUrl: string;
  slug: string;
  getToken?: () => Promise<string | null>;
}) {
  const fieldId = useId();
  const sessionId = useRef(newSessionId());
  const nextId = useRef(1);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || sending) return;
    setQuestion("");
    setError(null);
    setSending(true);
    const userMessage: Message = { id: nextId.current++, role: "user", text };
    setMessages((current) => [...current, userMessage]);
    try {
      const headers: Record<string, string> = {
        Accept: "application/json",
        "Content-Type": "application/json",
      };
      const token = getToken ? await getToken() : null;
      if (token) headers.Authorization = `Bearer ${token}`;
      const path = getToken ? "viewer" : "public";
      const response = await fetch(`${apiBaseUrl}/${path}/p/${encodeURIComponent(slug)}/chat`, {
        method: "POST",
        headers,
        body: JSON.stringify({ question: text, session_id: sessionId.current }),
      });
      const payload = (await response.json().catch(() => null)) as
        Answer | { detail?: string } | null;
      if (!response.ok) {
        const detail = payload && "detail" in payload ? payload.detail : null;
        throw new Error(detail || "The data assistant couldn't answer. Try again.");
      }
      const answer = payload as Answer;
      setMessages((current) => [
        ...current,
        { id: nextId.current++, role: "assistant", text: answer.answer, answer },
      ]);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The data assistant couldn't answer.");
    } finally {
      setSending(false);
    }
  }

  return (
    <section
      aria-labelledby={`${fieldId}-heading`}
      className="rounded-xl border border-slate-200 bg-white p-4"
    >
      <div className="mb-4">
        <h2 id={`${fieldId}-heading`} className="text-lg font-semibold">
          Ask this dashboard
        </h2>
        <p className="mt-1 text-sm text-slate-600">
          AI-generated answers can be wrong. Check the data sources shown with each answer.
        </p>
      </div>
      {messages.length > 0 && (
        <ol aria-label="Conversation" className="mb-4 flex max-h-96 flex-col gap-3 overflow-auto">
          {messages.map((message) => (
            <li
              key={message.id}
              className={`max-w-3xl rounded-lg px-3 py-2 text-sm ${
                message.role === "user" ? "self-end bg-slate-900 text-white" : "bg-slate-100"
              }`}
            >
              <p>{message.text}</p>
              {message.answer && (
                <div className="mt-2 border-t border-slate-300 pt-2 text-xs text-slate-600">
                  <span className="rounded-full border border-slate-300 px-2 py-0.5">
                    {message.answer.status === "exploratory" ? "Exploratory" : "Refused"}
                  </span>
                  {message.answer.provenance.length > 0 && (
                    <details className="mt-2">
                      <summary className="cursor-pointer font-medium">Data sources</summary>
                      <ul className="mt-1 list-disc pl-5">
                        {message.answer.provenance.map((source) => (
                          <li key={`${source.source_id}-${source.filters.join("-")}`}>
                            {source.label}
                            {source.filters.length ? ` · ${source.filters.join(", ")}` : ""}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1">
          <label htmlFor={fieldId} className="mb-1 block text-sm font-medium">
            Question about this dashboard
          </label>
          <input
            id={fieldId}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            maxLength={2000}
            disabled={sending}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            placeholder="For example, show deals by unit type"
          />
        </div>
        <button
          type="submit"
          disabled={sending || !question.trim()}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          {sending ? "Asking…" : "Ask"}
        </button>
      </form>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error}
        </p>
      )}
    </section>
  );
}
