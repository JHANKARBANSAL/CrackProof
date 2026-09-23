# Live persona avatars

Open AI interview panel, review the resume/JD briefing, and select an interviewer.
The checked Start with live avatar option connects after the first question is saved.
Uncheck it for text practice. Reopening a saved session never connects automatically;
select Enable live interviewer to resume video. Ordinary page loads do not create streams.

## Current delivery and limits

New sessions keep one selected interviewer for all six questions in a large room.
The same stream stays connected across answers, avoiding repeated avatar startup.
Older saved sessions retain their original persona rotation. Three simultaneous
streams are not created.

After interviewer speech ends, automatic mode opens the microphone. After at least
half a second of detected speech and roughly 2.2 seconds of silence, recording stops
and the existing transcription endpoint processes the audio. This is turn-based
transcription, not streaming word-by-word recognition or interruptible duplex chat.
Finish my answer remains available. Turn off automatic submission to review/edit first.
Question captions and typed answers are collapsed by default.
The backend ignores client-supplied question text and speaks only the saved question.
No independent avatar LLM runs the interview; the transport callback returns no text.

Technical one-to-one sessions reuse evaluate_answer and select_probe_strategy.
Evaluation is checkpointed before the next question to avoid repeating it on a
generation retry. Project/hiring interviews use conversational follow-ups and coaching,
not the technical correctness rubric. Resume/JD context shapes question generation.
JD PDF/TXT uploads extract text without an AI call; candidates review and save it.
End interview stops media immediately and creates a report from submitted answers,
including an honest empty report if no answer was submitted. Reports and conversations
appear in Practice history. Interrupted report generation can be retried there.

## Providers

Default: AVATAR_PROVIDER=anam. Reuses ANAM_API_KEY and optionally ANAM_AVATAR_ID
for the initial gallery selection. ANAM_VOICE_ID and ANAM_LLM_ID are not used by
this Agora avatar bridge. Agora managed TTS supplies speech at 24 kHz.

Alternative: set AVATAR_PROVIDER=liveavatar and LIVEAVATAR_API_KEY on the server.
LIVEAVATAR_AVATAR_ID is optional. Use a LiveAvatar key, not an assumed interchangeable
HeyGen key. No LiveAvatar key was present during development, so that provider has
only mocked contract tests. Missing credentials never silently switch providers.

Gallery IDs and images may be displayed; certificates and API keys never leave
the backend for the browser. Browser tokens are short-lived and channel scoped.
The gallery currently offers up to the first 100 accessible provider avatars.

## Verified account facts (September 21, 2026)

- Agora REST authentication succeeded.
- Anam avatar listing and concurrency checks succeeded. This account reported a
  concurrency limit of 1, 0 active sessions, and capacity to start one session.
  This does not prove a free credit balance or authorize overage charges.
- LiveAvatar's public free plan listed 1 concurrent session, a maximum 2-minute
  session and 10 monthly credits. Verify current account terms before switching.
- The supplied VoisLabs and ElevenLabs avatar pages describe script-to-video
  generation; those pages do not establish a compatible live RTC avatar API.

Avatar minutes, Agora usage and LLM tokens are separate meters. This change avoids
three simultaneous streams and duplicate LLM interview calls; it cannot guarantee
an unlimited free interview. Review included credits and disable overage in the
provider account if a strict zero-spend limit is required. No account plan, billing
setting or purchase was changed during implementation. A short live verification
stream was started and stopped; provider access does not prove a free credit balance.

## Connection fix and verification (September 21, 2026)

Agora RTC 4.24.8 rejects Chrome's `goog-sped-v1` ICE-option token with an Invalid space
error before the cloud agent starts. ui/patchAgoraSdp.mjs changes only the installed
SDK's ICE-options parser to accept SDP tokens. It preserves the SDP and fails the
build if the expected SDK implementation changes. A regression test reproduces
the original rejection and verifies the correction. Network stages have deadlines
and safe progress/error messages instead of an unlimited Connecting spinner.

The local browser received real Anam video and the agent speaking event after the
fix. The prepare-to-speak sequence took about 19 seconds on this connection; cloud
avatar startup is still required once. The test stream was closed and Anam reported
zero active sessions. Exact audible wording/lip-sync and a full conversation with
a real microphone still need human verification. Automated React tests cover
speech completion, silence detection, answer submission, next-question speech,
connection reuse and exit during recording using mocked media/provider services.

Production React reduces react-dom from 1.08 MB to 132 KB; PostgreSQL connections
are pooled per worker. Locally observed panel requests improved from ~3.1s to ~1.4s.
LLM and transcription cloud calls have explicit timeouts. Live panel transcription
does not silently download/load a local Whisper model after a cloud failure.
Render deployment has not been performed by these changes; redeploy the current code
and server environment for parity with localhost.

References:
- [Agora Anam integration](https://docs.agora.io/en/ai/models/avatar/anam)
- [Agora LiveAvatar integration](https://docs.agora.io/en/ai/models/avatar/heygen)
- [LiveAvatar plans](https://www.liveavatar.com/)
- [VoisLabs supplied page](https://www.voislabs.com/talking-avatars)
- [ElevenLabs supplied page](https://elevenlabs.io/avatars)
