const { useEffect, useRef, useState } = window.React;
import { apiRequest } from "../api/client.js";
import { loadSDK } from "../hooks/useAgoraInterview.js";
import { Icon } from "./Icon.jsx";

export function AvatarPanel({ session, personas, disabled, onBusy, onMode, onListening, onSpeaking, autoStart = false }) {
  const [config, setConfig] = useState(null), [selected, setSelected] = useState({});
  const [enabled, setEnabled] = useState(false), [phase, setPhase] = useState("idle"), [error, setError] = useState("");
  const [videoReady, setVideoReady] = useState(false);
  const [stage, setStage] = useState("");
  const [disconnecting, setDisconnecting] = useState(false);
  const [previous, setPrevious] = useState(null), [checking, setChecking] = useState(true);
  const started = useRef(false), callbacks = useRef({ onListening, onSpeaking });
  callbacks.current = { onListening, onSpeaking };
  const room = useRef(null), media = useRef(null), controller = useRef(null), videoTarget = useRef(null);
  const alive = useRef(true), operation = useRef(false), lastQuestion = useRef(null), timeout = useRef(null);
  const generation = useRef(0), speechStarted = useRef(false);
  const expiry = useRef(null);
  const enabledRef = useRef(false), closingRef = useRef(null);
  const listenDelay = useRef(null);
  const current = useRef(session); current.current = session;
  const active = session.current;
  const path = action => `/api/panels/${session.id}/avatar/${action}`;

  async function post(action, data) {
    const result = await apiRequest(path(action), data);
    if (!result.ok) throw new Error(result.message);
    return result;
  }
  async function closeRoom() {
    clearTimeout(timeout.current);
    clearTimeout(listenDelay.current);
    clearTimeout(expiry.current);
    controller.current?.abort();
    await media.current?.close(); media.current = null;
    const previous = room.current;
    if (previous) {
      await post("stop", { room_id: previous.room_id });
      room.current = null;
    }
    if (alive.current) setVideoReady(false);
  }
  function release() {
    if (!closingRef.current) {
      if (alive.current) setDisconnecting(true);
      closingRef.current = closeRoom().finally(() => { closingRef.current = null; if (alive.current) setDisconnecting(false); });
    }
    return closingRef.current;
  }
  function problem(message) {
    if (!alive.current) return;
    generation.current++;
    enabledRef.current = false;
    clearTimeout(timeout.current); setPhase("error"); setError(message); onBusy(false);
    setEnabled(false); onMode(false); lastQuestion.current = null;
    release().catch(() => {});
  }
  async function checkAvailability() {
    setChecking(true);
    const [result, status] = await Promise.all([apiRequest("/api/avatars/config"), apiRequest(path("status"))]);
      if (!alive.current) return;
      setConfig({ ...result, ready: !!result.ready && !!status.ok });
      setPrevious(status.ok ? status.previous : null);
      if (!status.ok) setError(status.message);
      setSelected(old => {
        const choices = { ...old };
        personas.forEach((persona, index) => {
          if (!result.avatars?.some(item => item.id === old[persona.id])) choices[persona.id] = result.avatars?.[index % Math.max(1, result.avatars?.length || 0)]?.id || "";
        });
        return choices;
      });
      setChecking(false);
  }
  async function closePrevious() {
    setDisconnecting(true); setError("");
    try {
      await post("stop", { room_id: previous.room_id });
      setPrevious(null); await checkAvailability();
    } catch (failure) { if (alive.current) setError(failure.message); }
    finally { if (alive.current) setDisconnecting(false); }
  }
  useEffect(() => {
    checkAvailability();
    const leave = () => {
      enabledRef.current = false;
      controller.current?.abort();
      media.current?.close();
      if (room.current) fetch(path("stop"), { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ room_id: room.current.room_id }), keepalive: true }).catch(() => {});
    };
    window.addEventListener("pagehide", leave);
    return () => { alive.current = false; generation.current++; clearTimeout(timeout.current); clearTimeout(expiry.current); clearTimeout(listenDelay.current); leave(); onBusy(false); onMode(false); window.removeEventListener("pagehide", leave); };
  }, []);

  useEffect(() => {
    if (autoStart && config?.ready && active && !disabled && !checking && !previous && !started.current) {
      started.current = true; enabledRef.current = true; lastQuestion.current = null; setEnabled(true); onMode(true);
    }
  }, [autoStart, config?.ready, active?.number, disabled, checking, previous]);

  async function runQuestion() {
    if (operation.current || !active || !enabledRef.current) return;
    operation.current = true;
    const version = generation.current;
    const cancelled = () => !alive.current || !enabledRef.current || generation.current !== version;
    const number = active.number;
    setError(""); setPhase("connecting"); setStage("Preparing your interviewer…"); onBusy(true);
    try {
      if (room.current?.persona !== active.persona) {
        await release();
        if (cancelled()) return;
        const prepared = await post("prepare", { request_id: crypto.randomUUID(), question_number: number, avatar_id: selected[active.persona] });
        room.current = prepared.connection;
        if (cancelled()) { await release(); return; }
        expiry.current = setTimeout(() => problem("Avatar session time limit reached. Your saved interview is available below."), Math.max(0, prepared.connection.expires_at * 1000 - Date.now()));
        const abort = new AbortController(); controller.current = abort;
        const sdk = await loadSDK();
        if (abort.signal.aborted) return;
        media.current = await sdk.connectAvatar(prepared.connection, videoTarget.current, {
          onStage: message => { if (!cancelled()) setStage(message); },
          onPlaybackBlocked: () => { if (!cancelled()) setError("Browser audio is paused. Press Play interviewer audio to hear the question."); },
          onVideo: ready => { if (alive.current) setVideoReady(ready); },
          onSpeaking: speaking => {
            if (cancelled()) return;
            if (speaking) { clearTimeout(listenDelay.current); speechStarted.current = true; setPhase("speaking"); onBusy(true); callbacks.current.onSpeaking?.(); }
            else if (speechStarted.current) {
              clearTimeout(listenDelay.current);
              // Allow buffered avatar audio to finish; a later speech chunk cancels this handoff.
              speechStarted.current = false; clearTimeout(timeout.current);
              listenDelay.current = setTimeout(() => {
                if (!cancelled()) { setPhase("listening"); onBusy(false); callbacks.current.onListening?.(); }
              }, 800);
            }
          }, onError: problem
        }, abort.signal);
        if (abort.signal.aborted || cancelled()) { await release(); return; }
        setStage("Starting your live avatar…");
        await post("connect", { room_id: room.current.room_id });
        if (cancelled()) return;
        setStage("Waiting for the avatar video…");
        await media.current.waitForVideo();
      }
      if (cancelled() || current.current.current?.number !== number) return;
      lastQuestion.current = number;
      speechStarted.current = false;
      setPhase("speaking");
      timeout.current = setTimeout(() => problem("Speech confirmation timed out. Disconnect the avatar to continue with the saved question."), 90000);
      await post("speak", { room_id: room.current.room_id, question_number: number });
    } catch (failure) {
      try { await release(); } catch { /* Explicit disconnect remains available to retry cleanup. */ }
      if (!cancelled()) problem(failure.message || "Avatar unavailable. Continue with standard practice.");
    } finally { operation.current = false; }
  }
  useEffect(() => {
    if (!enabled) return;
    if (session.status !== "active") { disconnect(); return; }
    if (active && !disabled && !error && lastQuestion.current !== active.number) runQuestion();
  }, [enabled, active?.number, session.status, disabled]);

  async function disconnect() {
    generation.current++;
    enabledRef.current = false;
    setEnabled(false); onMode(false); onBusy(false); setPhase("idle");
    try { await release(); } catch (failure) { problem(failure.message); }
  }
  return <section className="card avatar-panel" aria-label="Live avatar panel">
    <div className="avatar-panel-heading"><div><span className="eyebrow">YOUR INTERVIEWER</span><h2>{personas.find(item => item.id === active?.persona || item.id === session.selected_persona)?.name || "Live interview"}</h2></div><span className="pill pill-g">One-to-one</span></div>
    <p className="small muted">{config?.message || "Checking avatar availability…"}</p>
    {stage.startsWith("Network interrupted") && <p className="setup-notice" role="status">{stage}</p>}
    {previous && !enabled && <p className="setup-notice">A previous connection for this interview is still open. Close it before reconnecting here. This also disconnects that interview in another tab.</p>}
    <div className="avatar-grid avatar-one-to-one">{personas.filter(item => item.id === (session.selected_persona || active?.persona || room.current?.persona || "technical")).map(persona => {
      const choice = config?.avatars?.find(item => item.id === selected[persona.id]);
      const isActive = enabled && persona.id === (active?.persona || room.current?.persona);
      return <article className={`avatar-tile ${isActive ? "avatar-tile-active" : ""}`} key={persona.id}>
        <div className="avatar-frame">
          {choice?.image ? <img src={choice.image} alt={`${choice.name} avatar portrait`} referrerPolicy="no-referrer"/> : <Icon name="users" size={52}/>}
          {isActive && <div className="avatar-video" ref={videoTarget}/>}
          <span className="avatar-badge">{isActive && videoReady ? phase === "speaking" ? "Speaking · live" : "Live video" : isActive ? "Connecting" : "Portrait · not live"}</span>
        </div>
        <div className="avatar-tile-info"><strong>{persona.name}</strong><label className="small">Appearance<select className="inp" value={selected[persona.id] || ""} disabled={enabled || disabled} onChange={event => setSelected(previous => ({ ...previous, [persona.id]: event.target.value }))}>{(config?.avatars || []).map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label></div>
      </article>;
    })}</div>
    {error && <p className="formError" role="alert">{error}</p>}
    <div className="setup-actions">
      {!enabled ? <button className="btn btn-primary" disabled={!config?.ready || !active || disabled || operation.current || disconnecting || checking || !!previous} onClick={() => { window.speechSynthesis?.cancel(); enabledRef.current = true; lastQuestion.current = null; setError(""); setEnabled(true); onMode(true); }}>Enable live interviewer</button> : <button className="btn btn-secondary" onClick={disconnect}>Disconnect avatar</button>}
      {!enabled && <button className="btn btn-secondary" disabled={checking || disconnecting} onClick={() => { setError(""); checkAvailability(); }}>{checking ? "Checking availability…" : "Check availability again"}</button>}
      {!enabled && previous && <button className="btn btn-secondary" disabled={disconnecting} onClick={closePrevious}>Close previous connection</button>}
      {enabled && videoReady && <button className="btn" onClick={() => { media.current?.resumePlayback(); setError(""); }}>Play interviewer audio</button>}
      {!enabled && room.current && <button className="btn btn-secondary" onClick={disconnect}>Retry closing connection</button>}
      <span className="small muted" role="status">{phase === "speaking" ? "Your interviewer is asking the question…" : phase === "connecting" ? stage : phase === "listening" ? "Your turn to answer." : "Avatar streaming uses your provider credits only when enabled."}</span>
    </div>
  </section>;
}
