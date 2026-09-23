const { useRef, useState, useEffect } = window.React;
let sdkPromise;
export function loadSDK() {
  if (!sdkPromise) sdkPromise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "/live-voice.bundle.js";
    const timer = setTimeout(() => script.onerror(), 20000);
    script.onload = () => { clearTimeout(timer); resolve(window.CrackProofVoice); };
    script.onerror = () => { clearTimeout(timer); sdkPromise = null; script.remove(); reject(new Error("Live voice could not load. Retry your connection.")); };
    document.head.appendChild(script);
  });
  return sdkPromise;
}

export function useAgoraInterview(onError) {
  const handle = useRef(null), controller = useRef(null), version = useRef(0);
  const [connection, setConnection] = useState("disconnected");
  const [speaking, setSpeaking] = useState(false);
  const [caption, setCaption] = useState("");
  async function close() {
    version.current++;
    controller.current?.abort();
    const current = handle.current;
    handle.current = null;
    await current?.close();
  }
  useEffect(() => () => { close(); }, []);
  async function connect(credentials) {
    await close();
    const generation = version.current;
    const active = new AbortController();
    controller.current = active;
    setConnection("connecting");
    const sdk = await loadSDK();
    if (active.signal.aborted) return false;
    const update = fn => value => { if (generation === version.current) fn(value); };
    const result = await sdk.connectVoice(credentials, { onConnection: update(setConnection),
      onSpeaking: update(setSpeaking), onCaption: update(setCaption), onError: update(onError) }, active.signal);
    if (active.signal.aborted) { await result.close(); return false; }
    handle.current = result;
    return true;
  }
  return { connect, close, connection, speaking, caption, clearCaption: () => setCaption(""),
    listen: () => handle.current?.listen(), mute: () => handle.current?.mute(), finishAnswer: () => handle.current?.finishAnswer() };
}
