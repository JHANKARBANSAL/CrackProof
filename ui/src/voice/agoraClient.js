// Built separately and loaded only inside Live Interview.
import AgoraRTC from "agora-rtc-sdk-ng";
import AgoraRTM from "agora-rtm";
import { AgoraVoiceAI, AgoraVoiceAIEvents, TranscriptHelperMode } from "agora-agent-client-toolkit";
import { deadline, ConnectionTimeout } from "./deadline.js";

// Receive-only avatar connection. The existing panel recorder owns the microphone.
export async function connectAvatar(connection, target, events, signal) {
  AgoraRTC.setLogLevel(4);
  AgoraRTC.disableLogUpload();
  const rtc = AgoraRTC.createClient({ mode: "rtc", codec: "h264" });
  const rtm = new AgoraRTM.RTM(connection.app_id, String(connection.uid), { logLevel: "none", logUpload: false });
  let toolkit, closed = false, agentAudio, avatarAudio, video, videoWaiter, reconnectTimer, videoTimer;
  const close = async () => {
    if (closed) return;
    closed = true;
    clearTimeout(reconnectTimer); clearTimeout(videoTimer);
    AgoraRTC.onAutoplayFailed = undefined;
    videoWaiter?.reject(new Error("Avatar connection closed.")); videoWaiter = null;
    video?.stop(); agentAudio?.stop(); avatarAudio?.stop();
    toolkit?.unsubscribe(); toolkit?.destroy(); toolkit = null;
    await deadline(Promise.allSettled([rtc.leave(), rtm.logout()]), "Closing connection", null, 3000).catch(() => {});
  };
  signal.addEventListener("abort", close, { once: true });
  const check = () => { if (closed || signal.aborted) throw new Error("Avatar connection closed."); };
  AgoraRTC.onAutoplayFailed = () => { if (!closed) events.onPlaybackBlocked?.(); };
  rtc.on("user-published", async (user, type) => {
    const uid = String(user.uid);
    if (closed || ![connection.agent_uid, connection.avatar_uid].includes(uid)) return;
    if (type === "video" && uid !== connection.avatar_uid) return;
    try {
      await rtc.subscribe(user, type); check();
      if (type === "video") { clearTimeout(videoTimer); video = user.videoTrack; video.play(target, { fit: "contain" }); videoWaiter?.resolve(); videoWaiter = null; events.onVideo(true); }
      if (type === "audio") {
        if (uid === connection.avatar_uid) { avatarAudio = user.audioTrack; agentAudio?.stop(); avatarAudio.play(); }
        else { agentAudio = user.audioTrack; if (!avatarAudio) agentAudio.play(); }
      }
    } catch { if (!closed) events.onError("Avatar media could not play. Disconnect and retry, or continue with the question text."); }
  });
  rtc.on("user-unpublished", (user, type) => {
    if (String(user.uid) === connection.avatar_uid && type === "video" && !closed) {
      video = null; events.onVideo(false);
      clearTimeout(videoTimer);
      videoTimer = setTimeout(() => { if (!closed) events.onError("The avatar video did not recover. Reconnect to continue with your saved question."); }, 15000);
    }
  });
  rtc.on("connection-state-change", state => {
    if (closed) return;
    clearTimeout(reconnectTimer);
    if (state === "RECONNECTING") {
      events.onStage?.("Network interrupted. Restoring your video connection…");
      reconnectTimer = setTimeout(() => { if (!closed) events.onError("The video network did not recover. Reconnect to continue."); }, 18000);
    } else if (state === "CONNECTED") events.onStage?.("");
    else if (state === "DISCONNECTED") events.onError("Avatar connection ended. Reconnect to continue with your saved question.");
  });
  rtc.on("token-privilege-did-expire", () => { if (!closed) events.onError("Avatar connection expired. Reconnect to continue."); close(); });
  try {
    events.onStage?.("Connecting video network…");
    await deadline(rtc.join(connection.app_id, connection.channel, connection.token, connection.uid).then(value => {
      if (closed) rtc.leave().catch(() => {}); return value;
    }), "Video network timed out. Check your connection or try another network.", signal); check();
    events.onStage?.("Connecting interviewer controls…");
    await deadline(rtm.login({ token: connection.token }).then(value => {
      if (closed) rtm.logout().catch(() => {}); return value;
    }), "Interviewer controls timed out. Check Agora Signaling access.", signal); check();
    await deadline(rtm.subscribe(connection.channel, { withMessage: true, withPresence: true }), "Interviewer channel timed out.", signal); check();
    toolkit = await deadline(AgoraVoiceAI.init({ rtcEngine: rtc, rtmConfig: { rtmEngine: rtm },
      renderMode: TranscriptHelperMode.TEXT, enableLog: false, enableAgoraMetrics: false }).then(value => {
        if (closed) { value.unsubscribe(); value.destroy(); } return value;
      }), "Interviewer controls could not initialize.", signal); check();
    toolkit.on(AgoraVoiceAIEvents.AGENT_SPEAKING_CHANGED, (uid, speaking) => {
      if (!closed && String(uid) === connection.agent_uid) events.onSpeaking(speaking);
    });
    toolkit.on(AgoraVoiceAIEvents.AGENT_ERROR, () => { if (!closed) events.onError("The avatar provider could not continue. Disconnect and retry or use standard practice."); });
    toolkit.subscribeMessage(connection.channel);
    return { close, resumePlayback() {
      check(); (avatarAudio || agentAudio)?.play(); video?.play(target, { fit: "contain" });
    }, waitForVideo() {
      check();
      if (video) return Promise.resolve();
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => { videoWaiter = null; reject(new Error("The avatar video did not arrive. Check provider access and retry.")); }, 45000);
        videoWaiter = { resolve: () => { clearTimeout(timer); resolve(); }, reject: error => { clearTimeout(timer); reject(error); } };
      });
    } };
  } catch (error) {
    await close();
    // Only our own safe timeout messages reach the UI, never SDK credential details.
    const safe = error instanceof ConnectionTimeout;
    throw new Error(safe ? error.message : "Could not join the video network. Check Agora RTC access and retry.");
  }
}

export async function connectVoice(connection, events, signal) {
  AgoraRTC.setLogLevel(4);
  AgoraRTC.disableLogUpload();
  const rtc = AgoraRTC.createClient({ mode: "rtc", codec: "vp8" });
  const rtm = new AgoraRTM.RTM(connection.app_id, String(connection.uid), { logLevel: "none", logUpload: false });
  let microphone, toolkit, closed = false;
  let finishRequest = null;
  let lastCaption = "";
  const pendingTimers = new Set();
  const close = async () => {
    if (closed) return;
    closed = true;
    pendingTimers.forEach(clearTimeout);
    finishRequest?.reject(new Error("Voice connection closed."));
    finishRequest = null;
    microphone?.close();
    toolkit?.unsubscribe();
    toolkit?.destroy();
    await deadline(Promise.allSettled([rtc.leave(), rtm.logout()]), "Closing connection", null, 3000).catch(() => {});
  };
  signal.addEventListener("abort", close, { once: true });
  const check = () => { if (closed || signal.aborted) throw new Error("Voice connection closed."); };
  rtc.on("user-published", async (user, type) => {
    if (String(user.uid) !== connection.agent_uid || type !== "audio" || closed) return;
    try { await rtc.subscribe(user, type); check(); user.audioTrack.play(); }
    catch { if (!closed) events.onError("Could not play interviewer audio. Check your browser audio permission."); }
  });
  rtc.on("connection-state-change", current => {
    if (closed) return;
    events.onConnection(current.toLowerCase());
    if (current === "DISCONNECTED" || current === "RECONNECTING") microphone?.setEnabled(false).catch(() => {});
  });
  rtc.on("token-privilege-will-expire", () => events.onError("Voice session is nearing its time limit. Finish and save your interview."));
  rtc.on("token-privilege-did-expire", () => { close(); events.onError("Voice session expired. End the interview to view saved feedback."); });
  rtm.addEventListener("status", event => {
    if (!closed && event.state === "FAILED") events.onError("Live captions disconnected. End this call and retry.");
  });
  try {
    microphone = await AgoraRTC.createMicrophoneAudioTrack({ AEC: true, ANS: true, AGC: true });
    check();
    await deadline(rtc.join(connection.app_id, connection.channel, connection.token, connection.uid).then(value => {
      if (closed) rtc.leave().catch(() => {}); return value;
    }), "Voice network timed out.", signal);
    check();
    await rtc.publish(microphone);
    await microphone.setEnabled(false);
    await deadline(rtm.login({ token: connection.token }).then(value => {
      if (closed) rtm.logout().catch(() => {}); return value;
    }), "Voice controls timed out.", signal);
    check();
    await rtm.subscribe(connection.channel, { withMessage: true, withPresence: true });
    toolkit = await AgoraVoiceAI.init({ rtcEngine: rtc, rtmConfig: { rtmEngine: rtm },
      renderMode: TranscriptHelperMode.TEXT, enableLog: false, enableAgoraMetrics: false });
    check();
    toolkit.on(AgoraVoiceAIEvents.AGENT_SPEAKING_CHANGED, (uid, speaking) => {
      if (!closed && uid === connection.agent_uid) events.onSpeaking(speaking);
    });
    toolkit.on(AgoraVoiceAIEvents.TRANSCRIPT_UPDATED, items => {
      const own = items.filter(item => item.uid === String(connection.uid));
      if (!closed && own.length) {
        const latest = own[own.length - 1];
        const key = `${latest.turn_id}:${latest.text}`;
        if (key !== lastCaption) { lastCaption = key; events.onCaption(latest.text); }
      }
    });
    toolkit.on(AgoraVoiceAIEvents.AGENT_ERROR, () => {
      if (!closed) events.onError("The voice provider reported a problem. Your saved interview is safe; end the call and retry.");
    });
    toolkit.on(AgoraVoiceAIEvents.USER_MANUAL_EOS, (uid, event) => {
      if (uid !== connection.agent_uid || !finishRequest || event.payload.requestId !== finishRequest.id) return;
      const pending = finishRequest;
      finishRequest = null;
      event.payload.success ? pending.resolve() : pending.reject(new Error("No completed speech turn was detected. Speak your answer and try again."));
    });
    toolkit.subscribeMessage(connection.channel);
    events.onConnection("connected");
    return {
      close,
      async listen() { check(); await microphone.setEnabled(true); },
      async mute() { if (!closed) await microphone.setEnabled(false); },
      async finishAnswer() {
        check();
        if (finishRequest) return;
        // Wait for Agora's acknowledgement, not merely RTM publish success.
        const id = crypto.randomUUID();
        try {
          await new Promise((resolve, reject) => {
            const timer = setTimeout(() => { finishRequest = null; reject(new Error("Speech confirmation timed out. Retry Finish answer.")); }, 12000);
            pendingTimers.add(timer);
            const settle = fn => value => { clearTimeout(timer); pendingTimers.delete(timer); fn(value); };
            finishRequest = { id, resolve: settle(resolve), reject: settle(reject) };
            toolkit.manualEOS(connection.agent_uid, id).catch(() => { finishRequest?.reject(new Error("Could not finish this answer. Please retry.")); finishRequest = null; });
          });
          await microphone.setEnabled(false);
        } catch (error) { throw error; }
      }
    };
  } catch {
    // A microphone may resolve after cancellation; always close that late track too.
    microphone?.close();
    await close();
    await deadline(Promise.allSettled([rtc.leave(), rtm.logout()]), "Closing connection", null, 3000).catch(() => {});
    throw new Error("Could not connect live voice. Allow microphone access and check that Agora RTC, Signaling and speech services are enabled.");
  }
}
