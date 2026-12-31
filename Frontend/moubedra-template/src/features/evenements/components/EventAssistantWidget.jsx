import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Bot, CalendarDays, MapPin, MessageCircle, Mic, MicOff, RotateCcw, Send, Sparkles, X } from "lucide-react";
import { useAuth } from "../../../app/AuthContext";

import { askEventAssistant } from "../api";

function fmtDate(iso) {
  if (!iso) return "Date à confirmer";
  return new Date(iso).toLocaleDateString("fr-TN", { day: "numeric", month: "short", year: "numeric" });
}

function starterSuggestions(role) {
  if (role === "organisateur") {
    return [
      "Quels événements ont besoin de bénévoles ?",
      "Rédige un post pour promouvoir un événement",
      "Événements des autres organisateurs",
    ];
  }
  if (role === "citoyen") {
    return [
      "Événements près de ma ville",
      "Où aider cette semaine ?",
      "Où en sont mes demandes ?",
    ];
  }
  return [
    "Quels événements sont ouverts ?",
    "Événements écologie ou solidarité",
    "Événements avec places libres",
  ];
}

function initialGreeting(role) {
  if (role === "organisateur") {
    return "Bonjour ! Je peux analyser vos événements, repérer ceux qui manquent de bénévoles ou rédiger un message d'annonce.";
  }
  if (role === "citoyen") {
    return "Bonjour ! Dites-moi ce que vous cherchez (ville, thème, disponibilités) ou demandez l'état de vos participations.";
  }
  return "Bonjour ! Posez-moi une question pour trouver un événement solidaire ouvert.";
}

export default function EventAssistantWidget() {
  const { user } = useAuth();
  const role = user?.role || "visiteur";
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [source, setSource] = useState(null);
  const [suggestions, setSuggestions] = useState(() => starterSuggestions(role));
  const [copiedId, setCopiedId] = useState(null);
  const [listening, setListening] = useState(false);
  const [speechSupported, setSpeechSupported] = useState(false);
  const [pos, setPos] = useState({ x: null, y: null });
  const [dragging, setDragging] = useState(false);
  const [messages, setMessages] = useState(() => [
    { id: "welcome", role: "assistant", text: initialGreeting(role), events: [] },
  ]);
  const listRef = useRef(null);
  const inputRef = useRef(null);
  const recognitionRef = useRef(null);
  const dragRef = useRef(null);

  // Restore saved drag position after mount (window is available), reset if off-screen
  useEffect(() => {
    try {
      const saved = localStorage.getItem("ev-assistant-pos");
      if (!saved) return;
      const p = JSON.parse(saved);
      if (
        p.x != null &&
        p.y != null &&
        p.x >= 0 &&
        p.x <= window.innerWidth - 170 &&
        p.y >= 0 &&
        p.y <= window.innerHeight - 70
      ) {
        setPos(p);
      } else {
        setPos({ x: null, y: null });
        localStorage.removeItem("ev-assistant-pos");
      }
    } catch { setPos({ x: null, y: null }); }
  }, []);

  useEffect(() => {
    setSuggestions(starterSuggestions(role));
    setMessages([{ id: `welcome-${role}`, role: "assistant", text: initialGreeting(role), events: [] }]);
    setSource(null);
  }, [role, user?.id]);

  useEffect(() => {
    if (!open) return undefined;
    requestAnimationFrame(() => {
      listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
      inputRef.current?.focus();
    });
    const onKey = (e) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    if (open) {
      requestAnimationFrame(() => {
        listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
      });
    }
  }, [messages, sending, open]);

  // Check speech recognition support
  useEffect(() => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
      setSpeechSupported(true);
      const recognition = new SpeechRecognition();
      recognition.lang = "fr-FR";
      recognition.interimResults = true;
      recognition.continuous = false;
      recognition.onresult = (event) => {
        const transcript = Array.from(event.results)
          .map((r) => r[0].transcript)
          .join("");
        console.log("speech result:", transcript);
        setInput(transcript);
      };
      recognition.onstart = () => console.log("speech started");
      recognition.onaudiostart = () => console.log("audio started");
      recognition.onspeechstart = () => console.log("speech detected");
      recognition.onend = () => { console.log("speech ended"); setListening(false); };
      recognition.onerror = (e) => { console.log("speech error:", e.error); setListening(false); };
      recognitionRef.current = recognition;
    }
  }, []);

  // Draggable assistant — user can place it anywhere
  const startDrag = (e) => {
    setDragging(true);
    const startX = e.clientX - (pos.x ?? 0);
    const startY = e.clientY - (pos.y ?? 0);
    const onMove = (ev) => {
      let nx = ev.clientX - startX;
      let ny = ev.clientY - startY;
      // Clamp to viewport so it never goes off-screen (FAB ~52px tall)
      nx = Math.max(10, Math.min(window.innerWidth - 200, nx));
      ny = Math.max(10, Math.min(window.innerHeight - 70, ny));
      setPos({ x: nx, y: ny });
    };
    const onUp = () => {
      setDragging(false);
      try { localStorage.setItem("ev-assistant-pos", JSON.stringify(pos)); } catch { }
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  // Reset position to default corner
  const resetPos = () => {
    setPos({ x: null, y: null });
    try { localStorage.removeItem("ev-assistant-pos"); } catch { }
  };

  const historyPayload = useMemo(
    () => messages.filter((m) => !String(m.id).startsWith("welcome")).map((m) => ({ role: m.role, text: m.text })),
    [messages],
  );

  const sendMessage = async (rawText) => {
    const text = (rawText ?? input).trim();
    if (!text || sending) return;
    setInput("");
    const userMsg = { id: `u-${Date.now()}`, role: "user", text, events: [] };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);
    try {
      const res = await askEventAssistant(text, historyPayload);
      setSource(res?.source || null);
      setSuggestions(Array.isArray(res?.suggestions) ? res.suggestions : []);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: res?.reply || "Je n'ai pas trouvé de réponse pour le moment.",
          events: Array.isArray(res?.events) ? res.events : [],
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          text: err?.message || "Impossible de joindre l'assistant pour le moment.",
          events: [],
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const copyMessage = (id, text) => {
    navigator.clipboard?.writeText(text).then(() => {
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 1500);
    });
  };

  const toggleMic = () => {
    if (!recognitionRef.current) { console.log("no recognition"); return; }
    if (listening) {
      recognitionRef.current.stop();
      setListening(false);
    } else {
      setInput("");
      try {
        recognitionRef.current.start();
        setListening(true);
      } catch (e) {
        console.log("start error:", e);
      }
    }
  };

  const resetChat = () => {
    setSuggestions(starterSuggestions(role));
    setMessages([{ id: `welcome-${Date.now()}`, role: "assistant", text: initialGreeting(role), events: [] }]);
    setSource(null);
  };

  return (
    <div
      className="ev-chat-dock"
      style={{
        ...(pos.x != null && pos.y != null ? { left: pos.x, top: pos.y } : { right: 24, top: 24 }),
        position: "fixed",
        zIndex: 9999,
        transform: "none",
        willChange: "transform",
      }}
    >
      {open && (
        <section className="ev-chat-box" aria-label="Assistant événements">
          <header
            className="ev-chat-head"
            onMouseDown={startDrag}
            style={{ cursor: dragging ? "grabbing" : "grab" }}
          >
            <div className="ev-chat-head-id">
              <span className="ev-chat-avatar" aria-hidden="true">
                <Sparkles size={17} />
              </span>
              <div>
                <h3>Assistant Événements</h3>
                <p>Trouvez une action ou suivez vos demandes</p>
              </div>
            </div>
            <div className="row" style={{ gap: 6 }}>
              {source && (
                <span className={`ev-chat-source ${source === "gemini" ? "gemini" : "local"}`}>
                  {source === "gemini" ? "✦ Gemini IA" : "● Local"}
                </span>
              )}
              <button type="button" className="ev-chat-iconbtn" onClick={resetPos} aria-label="Réinitialiser la position" title="Réinitialiser la position">
                <RotateCcw size={16} aria-hidden="true" />
              </button>
              <button type="button" className="ev-chat-iconbtn" onClick={resetChat} aria-label="Nouvelle conversation" title="Nouvelle conversation">
                <RotateCcw size={16} aria-hidden="true" />
              </button>
              <button type="button" className="ev-chat-iconbtn" onClick={() => setOpen(false)} aria-label="Fermer l'assistant">
                <X size={18} aria-hidden="true" />
              </button>
            </div>
          </header>

          <div ref={listRef} className="ev-chat-msgs" role="log" aria-live="polite">
            {messages.length === 1 && messages[0].id.startsWith("welcome") && (
              <div className="ev-chat-empty-state">
                <div className="icon-wrap">
                  <Sparkles size={24} />
                </div>
                <h4>Assistant Événements</h4>
                <p>{messages[0].text}</p>
                <div className="ev-chat-suggest-grid">
                  {starterSuggestions(role).map((s) => (
                    <button
                      key={s}
                      type="button"
                      className="ev-chat-suggest-card"
                      onClick={() => sendMessage(s)}
                      disabled={sending}
                    >
                      <span className="icon"><MessageCircle size={14} /></span>
                      <span>{s}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m) => (
              <div key={m.id} className={`ev-chat-msg ${m.role}`}>
                <div className="ev-chat-bubble">{m.text}</div>
                {m.role === "assistant" && m.id !== "welcome" && (
                  <div className="ev-chat-msg-actions">
                    <button
                      type="button"
                      className={`ev-chat-msg-action ${copiedId === m.id ? "copied" : ""}`}
                      onClick={() => copyMessage(m.id, m.text)}
                      aria-label="Copier la réponse"
                      title="Copier"
                    >
                      {copiedId === m.id ? "✓" : "📋"}
                    </button>
                  </div>
                )}
                {m.events?.length > 0 && (
                  <div className="ev-chat-cards">
                    {m.events.map((ev) => (
                      <Link key={ev.id} to={`/evenements/${ev.id}`} className="ev-chat-card" onClick={() => setOpen(false)}>
                        <div className="ev-chat-card-title">{ev.titre}</div>
                        <div className="ev-chat-card-meta">
                          <span><CalendarDays size={13} aria-hidden="true" /> {fmtDate(ev.date_evenement)}</span>
                          {(ev.ville || ev.lieu) && <span><MapPin size={13} aria-hidden="true" /> {ev.ville || ev.lieu}</span>}
                        </div>
                        <div className="ev-chat-card-foot">
                          <span>{ev.places_restantes ?? 0} place(s) libre(s)</span>
                          <span className="ev-chat-go">Voir <ArrowRight size={13} aria-hidden="true" /></span>
                        </div>
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {sending && (
              <div className="ev-chat-msg assistant">
                <div className="ev-chat-bubble typing">
                  <Bot size={15} aria-hidden="true" />
                  <span>Réflexion en cours</span>
                  <span className="ev-chat-typing-dots"><span /><span /><span /></span>
                </div>
              </div>
            )}
          </div>

          {suggestions.length > 0 && messages.length > 1 && (
            <div className="ev-chat-chips" aria-label="Suggestions">
              {suggestions.map((s) => (
                <button key={s} type="button" className="ev-chat-chip" onClick={() => sendMessage(s)} disabled={sending}>
                  {s}
                </button>
              ))}
            </div>
          )}

          <form
            className="ev-chat-form"
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage();
            }}
          >
            <label htmlFor="ev-assistant-input" className="sr-only">Posez une question sur les événements</label>
            <input
              ref={inputRef}
              id="ev-assistant-input"
              type="text"
              placeholder="Posez votre question…"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={400}
              disabled={sending}
            />
            {speechSupported && (
              <button
                type="button"
                className={`ev-chat-mic ${listening ? "listening" : ""}`}
                onClick={toggleMic}
                disabled={sending}
                aria-label={listening ? "Arrêter l'écoute" : "Parler"}
                title={listening ? "Arrêter" : "Parler"}
              >
                {listening ? <MicOff size={16} aria-hidden="true" /> : <Mic size={16} aria-hidden="true" />}
              </button>
            )}
            <button type="submit" className="ev-chat-send" disabled={sending || !input.trim()} aria-label="Envoyer">
              <Send size={16} aria-hidden="true" />
            </button>
          </form>
        </section>
      )}

      <button
        type="button"
        className={`ev-chat-fab attention ${dragging ? "dragging" : ""}`}
        onMouseDown={startDrag}
        onClick={() => setOpen((v) => !v)}
        style={{ cursor: dragging ? "grabbing" : "grab" }}
        aria-expanded={open}
        aria-label={open ? "Fermer l'assistant événements" : "Ouvrir l'assistant événements"}
      >
        {open ? <X size={20} aria-hidden="true" /> : (
          <>
            <Sparkles size={18} className="sparkle" aria-hidden="true" />
            <span>Assistant IA</span>
          </>
        )}
      </button>
    </div>
  );
}

