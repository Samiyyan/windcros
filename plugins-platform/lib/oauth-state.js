'use strict';
// In-memory store for GitHub OAuth `state` tokens (login CSRF protection).
// Single-instance safe. For multi-instance Vercel, back this with Supabase/S3.
const oauthStates = new Map(); // state -> { createdAt }
const TTL = 10 * 60 * 1000;

function putState(state) {
  oauthStates.set(state, { createdAt: Date.now() });
  gc();
}
function consumeState(state) {
  const v = oauthStates.get(state);
  oauthStates.delete(state);
  return v || null;
}
function gc() {
  const now = Date.now();
  for (const [k, v] of oauthStates) if (now - v.createdAt > TTL) oauthStates.delete(k);
}

module.exports = { putState, consumeState, TTL };