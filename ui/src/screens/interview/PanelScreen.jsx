const { useEffect, useRef, useState } = window.React;
import { apiRequest } from "../../api/client.js";
import { usePanelVoice } from "../../hooks/usePanelVoice.js";
import { Icon } from "../../components/Icon.jsx";
import { AvatarPanel } from "../../components/AvatarPanel.jsx";

export function PanelScreen({ onSetup, isGuest, initialPanelId, onHistory }) {
  const [lobby, setLobby] = useState(null), [session, setSession] = useState(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [draft, setDraft] = useState(""), [heard, setHeard] = useState("");
  const [avatarBusy, setAvatarBusy] = useState(false), [avatarMode, setAvatarMode] = useState(false);
  const [live, setLive] = useState(true), [handsFree, setHandsFree] = useState(true);
  const [closing, setClosing] = useState(false);
  const alive = useRef(true), operation = useRef(0), locked = useRef(false), startToken = useRef(null);
  const listened = useRef(null);
  const voice = usePanelVoice(session?.id, session?.current?.number, setHeard, setError);
  const personas = lobby?.personas || [];
  const active = session?.current;
  const roomOpen = session?.status === "active" && !closing;
  const name = id => personas.find(persona => persona.id === id)?.name || id;
  const valid = version => alive.current && version === operation.current;

  useEffect(() => {
    loadLobby();
    if (initialPanelId) open(initialPanelId);
    return () => { alive.current = false; operation.current++; window.speechSynthesis?.cancel(); };
  }, []);

  async function loadLobby() {
    const result = await apiRequest("/api/panels");
    if (alive.current) result.ok ? setLobby(result) : setError(result.message);
  }
  async function advance(state, version) {
    if (state.status === "completed" || state.current) return;
    const result = await apiRequest(`/api/panels/${state.id}/advance`, {});
    if (!valid(version)) return;
    if (result.session) setSession(result.session);
    if (!result.ok) setError(result.message);
  }
  async function perform(action) {
    if (locked.current) return;
    locked.current = true;
    const version = ++operation.current;
    setBusy(true); setError("");
    try { await action(version); }
    finally { if (version === operation.current) { locked.current = false; if (alive.current) setBusy(false); } }
  }
  function start(persona) {
    perform(async version => {
      startToken.current ||= crypto.randomUUID();
      const result = await apiRequest("/api/panels/start", { request_id: startToken.current, persona });
      if (!valid(version)) return;
      if (!result.ok) { setError(result.message); return; }
      startToken.current = null; listened.current = null;
      setClosing(false); setSession(result.session); setDraft(""); setHeard("");
      await advance(result.session, version);
    });
  }
  function open(id) {
    perform(async version => {
      const result = await apiRequest(`/api/panels/${id}`);
      if (!valid(version)) return;
      if (!result.ok) { setError(result.message); return; }
      // Reopening history never starts a billable avatar automatically.
      setLive(false); setClosing(false); setSession(result.session); setDraft(""); setHeard("");
      listened.current = null;
      await advance(result.session, version);
    });
  }
  function submitAnswer(answer) {
    if (!answer.trim() || !active) return;
    setDraft(answer); setHeard("");
    perform(async version => {
      const result = await apiRequest(`/api/panels/${session.id}/answer`, { question_number: active.number, answer });
      if (!valid(version)) return;
      if (result.session) setSession(result.session);
      if (!result.ok) { setError(result.message); return; }
      setDraft("");
      await advance(result.session, version);
    });
  }
  useEffect(() => {
    if (heard && voice.phase === "idle" && avatarMode && handsFree && !closing && !busy) submitAnswer(heard);
  }, [heard, voice.phase, avatarMode, handsFree, closing, busy]);
  function listen() {
    if (!handsFree || closing || !active || listened.current === active.number) return;
    listened.current = active.number;
    voice.start(true);
  }
  async function finish() {
    // End stays available during recording, connection and AI generation.
    const version = ++operation.current;
    locked.current = true; voice.cancel(); window.speechSynthesis?.cancel();
    setClosing(true); setLive(false); setAvatarMode(false); setAvatarBusy(false); setBusy(true); setError(""); setHeard("");
    const result = await apiRequest(`/api/panels/${session.id}/finish`, {});
    if (!valid(version)) return;
    if (result.session) setSession(result.session);
    if (result.ok) { setDraft(""); await advance(result.session, version); }
    else { setError(result.message); setClosing(false); }
    if (valid(version)) { locked.current = false; setBusy(false); }
  }

  return <main className={`wrap panel-page ${roomOpen ? "panel-room" : ""}`}>
    <div className="panel-heading"><div><span className="eyebrow">THE INTERVIEW ROOM</span><h1>{session ? session.profile.target_role : "Who would you like to meet?"}</h1><p className="muted">{session ? `${name(session.selected_persona || active?.persona || "Interview panel")} · ${session.turns.length} answers saved` : "Choose one interviewer for a focused conversation about your experience."}</p></div>
      {session && (session.status === "active" ? <button className="btn btn-secondary" disabled={closing} onClick={finish}>End interview & save report</button> : <button className="btn btn-secondary" onClick={onHistory}>Practice history →</button>)}
    </div>
    {error && <p className="formError" role="alert">{error}</p>}
    {!lobby && <p role="status">Loading interview setup…</p>}
    {!session && lobby && <>
      <section className="card panel-card"><h2>Your interview briefing</h2>{lobby.profile ? <><p><strong>{lobby.profile.target_role}</strong> · {lobby.profile.experience_level}</p><p>{lobby.profile.skills.join(", ")}</p><p className="small muted">{lobby.profile.projects.length} resume projects · {lobby.profile.job_description ? "Company JD included" : "Add a company JD for more targeted questions"}</p></> : <p>Save your target role, resume details and skills first.</p>}
        <div className="setup-actions"><button className="btn btn-secondary" onClick={onSetup}>Resume & company JD</button><label><input type="checkbox" checked={live} onChange={event => setLive(event.target.checked)}/> Start with live avatar</label></div>
        <p className="small muted">Six questions, or end whenever you like. Live mode records your answer after the interviewer finishes and submits it after a pause. Microphone permission is required. Avatar minutes use provider credits. Answers and feedback are saved {isGuest ? "in this guest browser session" : "with your account"}.</p>
      </section>
      <div className="panel-personas">{personas.map((persona, index) => <button key={persona.id} className="card panel-persona persona-choice" disabled={busy || !lobby.profile} onClick={() => start(persona.id)}><span className="panel-avatar"><Icon name={["code-xml", "layers", "users"][index]} size={24}/></span><h2>{persona.name}</h2><p className="small muted">{persona.focus}</p><strong>{busy ? "Preparing…" : "Enter interview →"}</strong></button>)}</div>
      <section className="panel-history"><h2>Saved interviews</h2>{!lobby.sessions.length && <p>Your conversations will appear here and in Practice history.</p>}{lobby.sessions.map(item => <button disabled={busy} className="card panel-history-row" key={item.id} onClick={() => open(item.id)}><span><strong>{item.target_role}</strong><br/>{new Date(item.created_at).toLocaleDateString()} · {item.answered} answers</span><span>{item.status === "completed" ? "View report" : "Resume"} →</span></button>)}</section>
    </>}
    {session && <>
      {roomOpen && !!personas.length && <AvatarPanel key={session.id} session={session} personas={personas} disabled={busy || voice.phase !== "idle"} onBusy={setAvatarBusy} onMode={setAvatarMode} onListening={listen} onSpeaking={() => { listened.current = null; voice.cancel(); }} autoStart={live}/>}
      {active && !closing && <section className="card panel-card conversation-controls">
        <span className="pill pill-g">Question {active.number} / 6</span>
        <p role="status" className="conversation-status">{voice.phase === "recording" ? `Listening to you · ${voice.seconds}s` : voice.phase === "transcribing" ? "Understanding your answer…" : voice.phase === "requesting" ? "Allow microphone access to answer…" : busy ? "Reviewing your answer…" : avatarBusy ? "Your interviewer is getting ready or speaking…" : "Ready for your answer"}</p>
        <div className="setup-actions"><button className="btn btn-primary" disabled={busy || avatarBusy || ["requesting", "transcribing"].includes(voice.phase)} onClick={() => voice.phase === "recording" ? voice.stop() : voice.start(avatarMode && handsFree)}>{voice.phase === "recording" ? "Finish my answer" : "Start microphone"}</button><label><input type="checkbox" checked={handsFree} onChange={event => setHandsFree(event.target.checked)}/> Submit after a pause</label></div>
        <p className="small muted">Pause for about 2 seconds when finished, or press Finish my answer. Turn off automatic submission to review first. Ending saves submitted answers only.</p>
        {voice.retryAvailable && <button className="btn btn-secondary" disabled={busy || avatarBusy || voice.phase !== "idle"} onClick={() => { setError(""); voice.retry(); }}>Retry transcription of my recording</button>}
        <details className="avatar-question"><summary>Question captions</summary><p>{active.question}</p>{!avatarMode && <button className="btn" onClick={() => { window.speechSynthesis?.cancel(); if (window.SpeechSynthesisUtterance) window.speechSynthesis.speak(new SpeechSynthesisUtterance(active.question)); }}>Read question aloud</button>}</details>
        {heard && <div className="panel-heard"><h3>Your transcript</h3><p>{heard}</p><button className="btn" onClick={() => { setDraft(heard); setHeard(""); }}>Edit answer</button><button className="btn btn-primary" disabled={busy} onClick={() => submitAnswer(heard)}>Submit answer</button></div>}
        <details open={!!draft || undefined}><summary>Type or edit an answer</summary><form onSubmit={event => { event.preventDefault(); submitAnswer(draft); }}><label>Your answer<textarea className="inp" rows={3} maxLength={6000} value={draft} disabled={busy || voice.phase !== "idle"} onChange={event => setDraft(event.target.value)}/></label><button className="btn btn-primary" disabled={busy || avatarBusy || voice.phase !== "idle" || !draft.trim()}>Submit answer</button></form></details>
      </section>}
      {!active && session.status !== "completed" && <section className="card panel-card" role="status"><h2>{session.status === "report_pending" ? "Preparing your saved report" : "Preparing the next question"}</h2><p>Your answers are saved. {busy ? "Please wait…" : "Continue when ready."}</p><button className="btn btn-primary" disabled={busy} onClick={() => perform(version => advance(session, version))}>Retry {session.status === "report_pending" ? "report" : "next question"}</button></section>}
      {session.report && <section className="card panel-card"><span className="pill pill-g">SAVED INTERVIEW REPORT</span><h2>Your practice takeaways</h2><p>{session.report.summary}</p><p className="small muted">Based on {session.turns.length} submitted answers. AI coaching is not a hiring decision. {session.turns.length < 6 && "This shortened interview provides limited evidence."}</p>{session.report.feedback.map(item => <article className="panel-feedback" key={item.question_number}><h3>Question {item.question_number}</h3><dl className="setup-summary"><dt>Strength</dt><dd>{item.strength}</dd><dt>Improve</dt><dd>{item.improvement}</dd><dt>Practice next</dt><dd>{item.practice_task}</dd></dl></article>)}</section>}
      {!!session.turns.length && <details className="card panel-transcript"><summary>Conversation & evaluations · {session.turns.length} answers</summary>{session.turns.map(turn => <article key={turn.number}><h3>{turn.number}. {name(turn.persona)}</h3><p>{turn.question}</p><p><strong>You:</strong> {turn.answer}</p>{turn.evaluation && <p><strong>Feedback:</strong> {turn.evaluation.reasoning} {turn.probe?.target && `Focus: ${turn.probe.target}`}</p>}</article>)}</details>}
    </>}
  </main>;
}
