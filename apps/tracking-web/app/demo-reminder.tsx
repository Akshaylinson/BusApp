"use client";
import { useState } from "react";
import { api, Lang } from "@transit/web-ui/client";
export default function DemoReminder({
  reference,
  lang,
}: {
  reference: string;
  lang: Lang;
}) {
  const [reply, setReply] = useState(""),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  async function send(command: string) {
    setBusy(true);
    try {
      const r = await api<{ reply: string }>("/demo/public-conversation", {
        method: "POST",
        body: JSON.stringify({ message: command }),
      });
      setReply(r.reply);
      setMessage("");
    } catch (e) {
      setReply((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div>
      {!reply ? (
        <button
          className="secondary"
          disabled={busy}
          onClick={() => send("BOARD " + reference)}
        >
          {lang === "en"
            ? "Try WhatsApp reminder in demo"
            : "ഡെമോ ഓർമ്മപ്പെടുത്തൽ പരീക്ഷിക്കുക"}
        </button>
      ) : (
        <form
          className="login"
          onSubmit={(e) => {
            e.preventDefault();
            send(message);
          }}
        >
          <p role="status" style={{ whiteSpace: "pre-line" }}>
            {reply}
          </p>
          <label className="field">
            {lang === "en" ? "Reply" : "മറുപടി"}
            <input
              required
              maxLength={100}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
            />
          </label>
          <button className="action" disabled={busy}>
            {lang === "en" ? "Send demo reply" : "മറുപടി അയയ്ക്കുക"}
          </button>
        </form>
      )}
    </div>
  );
}
