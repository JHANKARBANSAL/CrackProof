# Agora voice and avatar setup

Local integration is implemented. Real RTC audio/video, avatar lip sync and
cloud callbacks still need end-to-end provider verification. No paid avatar
session was started during development.

## Existing interview logic stays authoritative

- Knowledge Live Interview uses the existing InterviewSession, evaluator and probe
  selector. Agora sends final transcripts to the authenticated callback; the callback
  returns empty SSE. CrackProof evaluates, saves the next question and explicitly
  speaks its exact text after the UI displays it.
- Persona Panel uses its existing six-turn questions, recording/transcription,
  transcript review, follow-ups and coaching report. Optional avatars read the stored
  question. Their browser connection never publishes the candidate microphone.
- Persona coaching is separate from the knowledge evaluator. Avatar work does not
  turn HR/project answers into a textbook correctness score.

## Required server configuration

Reuse AGORA_APP_ID and AGORA_APP_CERTIFICATE. No customer secret or second LLM key
is needed for the avatar transport. Set CRACKPROOF_PUBLIC_URL to the deployed HTTPS
origin. The current origin is https://crackproof.onrender.com.

The local .env is ignored by Git and does not automatically transfer to Render.
Configure the required values in Render's environment without exposing them in logs.
For local voice tests with cloud callbacks, both servers must share the database;
separate SQLite files cannot share interview state.

The last deployment check returned HTTP 404 for /api/live/health, so the new
voice routes were not deployed there. Deploy the updated code before the real call.

## Build and verify

Run npm ci and npm run build. Both ui/app.bundle.js and ui/live-voice.bundle.js
are required; the large RTC bundle loads only when the user enables live media.
The Dockerfile includes both bundles.

Run:
- python -m unittest test_web test_candidate_profile test_panel test_live_interview test_avatar_panel test_rag_pipeline
- node --test tests/ui-regression.mjs

Managed speech, Conversational AI, RTC and Signaling must be enabled in Agora.
Availability checks do not verify account billing, media playback or entitlements.
Empty SSE plus explicit speak must be tested with the actual provider.

## Lifecycle

Cloud agents are explicitly stopped on disconnect/end. Browser-close cleanup is
best effort; the Agora idle timeout provides a fallback after the RTC participant
leaves. Tokens expire after 30 minutes. Reopening a saved knowledge voice interview
does not automatically resume its RTC call. Failed/ambiguous starts are not retried
automatically, to avoid duplicate sessions.

See [AVATAR_SETUP.md](AVATAR_SETUP.md) for provider selection, free-tier limits,
appearance selection and the remaining live avatar smoke test.

Official references:
- [Authentication](https://docs.agora.io/en/api-reference/api-ref/conversational-ai/authentication)
- [Custom LLM transport](https://docs.agora.io/en/ai/build/custom-model-integration/custom-llm)
- [Exact text speech](https://docs.agora.io/en/api-reference/api-ref/conversational-ai/speak)
- [Anam](https://docs.agora.io/en/ai/models/avatar/anam)
- [LiveAvatar](https://docs.agora.io/en/ai/models/avatar/heygen)
