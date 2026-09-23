const { useEffect, useRef, useState } = window.React;
import { apiRequest } from "../../api/client.js";
import { Icon } from "../../components/Icon.jsx";
import { useAgoraInterview } from "../../hooks/useAgoraInterview.js";

export function LiveInterviewScreen({ onPractice, onPanel, onReport }) {
  const [config, setConfig] = useState(null), [topic, setTopic] = useState("DBMS");
  const [session, setSession] = useState(null), [error, setError] = useState("");
  const [busy, setBusy] = useState(false), [submitted, setSubmitted] = useState(false);
  const alive = useRef(true), active = useRef(null), locked = useRef(false), stopping = useRef(false);
  const requestId = useRef(null), spoken = useRef(null), processed = useRef(null);
  const autoEnded = useRef(null);
  const voice = useAgoraInterview(setError);

  const update = state => { if (alive.current && state) { active.current = state; setSession(state); } };
  const endpoint = suffix => `/api/live/${active.current.id}/${suffix}`;
  async function load() {
    const result = await apiRequest("/api/live/config");
    if (!alive.current) return;
    if (result.ok) setConfig(result); else setError(result.message);
  }
  useEffect(() => {
    load();
    const release = () => {
      const current = active.current;
      if (current && current.voice !== "stopped") {
        fetch(`/api/live/${current.id}/stop`, { method: "POST", keepalive: true }).catch(() => {});
      }
    };
    window.addEventListener("pagehide", release);
    return () => { alive.current = false; release(); window.removeEventListener("pagehide", release); };
  }, []);

  async function perform(action) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true); setError("");
    try { await action(); }
    catch (failure) { if (alive.current) setError(failure.message || "Live interview could not continue. Please retry."); }
    finally { locked.current = false; if (alive.current) setBusy(false); }
  }
  async function post(action, data = {}) {
    const result = await apiRequest(endpoint(action), data);
    update(result.session);
    if (!result.ok) throw new Error(result.message || "Please retry this step.");
    return result;
  }
  async function start() {
    await perform(async () => {
      requestId.current ||= crypto.randomUUID();
      const result = await apiRequest("/api/live/start", { topic, request_id: requestId.current });
      update(result.session);
      if (!result.ok) throw new Error(result.message);
      if (!alive.current) return;
      const credentials = await post("credentials");
      if (!await voice.connect(credentials.connection)) return;
      await post("connect");
    });
  }

  // Poll only saved state. Captions and Agora callbacks cannot invent a UI question.
  useEffect(() => {
    if (!session || session.voice !== "active") return;
    let cancelled = false, timer;
    async function poll() {
      if (cancelled) return;
      const result = await apiRequest(`/api/live/${session.id}`);
      if (!cancelled && result.ok && !locked.current) update(result.session);
      if (!cancelled) timer = setTimeout(poll, 1200);
    }
    timer = setTimeout(poll, 1200);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [session?.id, session?.voice]);

  // React has committed the question before this effect requests its exact speech.
  useEffect(() => {
    if (!session || busy || stopping.current || session.voice !== "active") return;
    if (session.phase === "question" && voice.connection === "connected" && !session.error && spoken.current !== session.question_number) {
      spoken.current = session.question_number;
      voice.clearCaption(); setSubmitted(false);
      perform(() => post("speak", { question_number: session.question_number }));
    }
    if (session.phase === "received" && !session.error && processed.current !== session.question_number) {
      processed.current = session.question_number;
      voice.mute();
      perform(() => post("process"));
    }
    if (session.phase === "ended" && session.voice !== "stopped" && autoEnded.current !== session.id) {
      autoEnded.current = session.id;
      end();
    }
  }, [session?.phase, session?.voice, session?.question_number, busy, voice.connection]);

  useEffect(() => {
    if (!session || session.phase === "ended") return;
    const timer = setTimeout(() => {
      voice.close();
      if (alive.current) setError("This voice session reached its time limit. End the interview to keep your saved feedback.");
    }, Math.max(0, session.expires_at * 1000 - Date.now()));
    return () => clearTimeout(timer);
  }, [session?.id, session?.phase === "ended"]);

  async function beginAnswer() {
    await perform(async () => { await post("listen"); await voice.listen(); setSubmitted(false); });
  }
  async function finishAnswer() {
    await perform(async () => { await voice.finishAnswer(); setSubmitted(true); });
  }
  async function end() {
    stopping.current = true;
    await voice.close();
    await perform(async () => { await post("stop"); });
    stopping.current = false;
  }
  function backToLobby() {
    active.current = null; setSession(null); requestId.current = null;
    spoken.current = null; processed.current = null; setError(""); load();
  }

  return <main className="wrap live-page">
    <div className="panel-heading"><span className="eyebrow">LIVE INTERVIEW</span><h1>Your knowledge. A live conversation.</h1><p className="muted">Speak your answers. Follow-up questions come from your CrackProof evaluation.</p></div>
    {error && <p className="formError" role="alert">{error}</p>}
    {!session ? <>
      <section className="card live-intro"><div><span className="pill pill-g">VOICE INTERVIEW</span><h2>Meet your technical interviewer.</h2><p>Choose a subject and work through five questions. Listen, explain your answer, then select Finish answer. Your next question follows the concepts you need to explore.</p><p className="small muted">Your microphone audio is sent to Agora and its speech providers. Completed transcripts are saved and evaluated using your existing AI provider.</p></div><img src="/Images/interview-panel.png" alt="Illustrated interview panel" /></section>
      <section className="card live-setup"><label htmlFor="live-topic">Interview subject</label><select id="live-topic" className="inp" value={topic} disabled={busy} onChange={event => { setTopic(event.target.value); requestId.current = null; }}>{(config?.topics || ["DBMS"]).map(value => <option key={value}>{value}</option>)}</select>
        <p role="status" className="small muted">{config?.message || "Checking live interview availability…"}</p>
        <div className="setup-actions"><button className="btn btn-primary" disabled={busy || !config?.ready} onClick={start}><Icon name="mic" size={18}/>{busy ? "Preparing your interview…" : "Start live interview"}</button><button className="btn btn-secondary" disabled={busy} onClick={load}>Check availability</button></div>
      </section>
      <div className="live-options"><button className="card" onClick={onPractice}><Icon name="book-open"/><strong>Knowledge practice</strong><span>Record, review and evaluate at your own pace.</span></button><button className="card" onClick={onPanel}><Icon name="users"/><strong>Live avatar interview →</strong><span>See and speak with an interviewer about your resume and company JD.</span></button></div>
      {!!config?.sessions.length && <section className="panel-history"><h2>Your live interviews</h2>{config.sessions.map(item => <button className="card panel-history-row" key={item.id} onClick={() => update(item)}><span>{item.topic} · {item.answered} answers</span><span>{item.phase === "ended" ? "View saved feedback" : "View session"} →</span></button>)}</section>}
    </> : <>
      <section className="card live-room"><div className="live-room-header"><span className="pill pill-g">{session.topic} · {Math.min(session.question_number, 5)} / 5</span><span role="status">{voice.speaking ? "Interviewer speaking" : session.phase === "listening" ? submitted ? "Receiving transcript…" : "Your microphone is on" : busy ? "Preparing your next step…" : session.phase === "ended" ? "Interview ended" : "Microphone paused"}</span></div>
        <div className="live-interviewer"><Icon name={voice.speaking ? "audio-lines" : "mic"} size={34}/><div><strong>Technical interviewer</strong><p className="small muted">CrackProof interview · live voice</p></div></div>
        <h2>{session.question || "Preparing your question…"}</h2>
        {session.phase !== "ended" && <div className="setup-actions">
          {session.phase === "awaiting_answer" && <button className="btn btn-primary" disabled={busy || voice.speaking || voice.connection !== "connected"} onClick={beginAnswer}>Start my answer</button>}
          {session.phase === "listening" && <button className="btn btn-primary" disabled={busy || submitted} onClick={finishAnswer}>{submitted ? "Waiting for transcript…" : "Finish answer"}</button>}
          {session.error && ["question", "received", "evaluated"].includes(session.phase) && <button className="btn btn-secondary" disabled={busy} onClick={() => perform(() => post(session.phase === "question" ? "speak" : "process", { question_number: session.question_number }))}>Retry saved step</button>}
          <button className="btn btn-secondary" disabled={busy} onClick={end}>End interview</button>
        </div>}
        {(voice.caption || session.transcript) && <div className="live-caption"><h3>{submitted || session.phase !== "listening" ? "Your answer" : "Live captions"}</h3><p>{session.transcript || voice.caption}</p><small>Only the completed transcript is evaluated.</small></div>}
      </section>
      {session.last_evaluation && <section className="card live-feedback"><h2>Latest answer feedback</h2><p>{session.last_evaluation.evaluation?.reasoning}</p><p className="small muted">AI feedback based on your answer and the existing knowledge sources.</p></section>}
      {session.phase === "ended" && session.voice !== "stopped" && <button className="btn btn-secondary" disabled={busy} onClick={end}>Close voice connection</button>}
      {session.phase === "ended" && <section className="card live-feedback"><h2>{session.answered} answers saved</h2><p>{session.answered ? "Your evaluated answers are available in your practice history." : "No answers were evaluated in this session."}</p><div className="setup-actions">{session.report?.interview_id && <button className="btn btn-primary" onClick={() => onReport(session.report.interview_id)}>View saved report</button>}<button className="btn btn-secondary" onClick={backToLobby}>Back to live interviews</button></div></section>}
    </>}
  </main>;
}
