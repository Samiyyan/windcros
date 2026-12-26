'use strict';
// Signed, short-lived OAuth state travels in an HTTP-only cookie so the
// callback can validate it even when Vercel handles the two requests in
// different serverless instances.
const crypto = require('crypto');
const { env } = require('./shared');

const COOKIE = 'wc_oauth_state';
const TTL = 10 * 60;

function signature(state, issuedAt) {
  const secret = env('SESSION_SECRET');
  if (!secret) throw new Error('SESSION_SECRET is not configured.');
  return crypto.createHmac('sha256', secret).update(`${state}.${issuedAt}`).digest('hex');
}

function createStateCookie(state) {
  const issuedAt = Date.now();
  const value = `${state}.${issuedAt}.${signature(state, issuedAt)}`;
  const parts = [`${COOKIE}=${value}`, 'Path=/', 'HttpOnly', 'SameSite=Lax', `Max-Age=${TTL}`];
  if (env('NODE_ENV') === 'production') parts.push('Secure');
  return parts.join('; ');
}

function clearStateCookie() {
  const parts = [`${COOKIE}=`, 'Path=/', 'HttpOnly', 'SameSite=Lax', 'Max-Age=0'];
  if (env('NODE_ENV') === 'production') parts.push('Secure');
  return parts.join('; ');
}

function consumeState(state, cookieHeader) {
  if (!state || !cookieHeader) return false;
  const match = new RegExp(`(?:^|;)\\s*${COOKIE}=([^;]+)`).exec(cookieHeader);
  if (!match) return false;
  const [cookieState, timestamp, supplied] = decodeURIComponent(match[1]).split('.');
  const issuedAt = Number(timestamp);
  if (cookieState !== state || !Number.isFinite(issuedAt)) return false;
  const age = Date.now() - issuedAt;
  if (age < 0 || age > TTL * 1000) return false;
  const expected = signature(cookieState, issuedAt);
  const a = Buffer.from(supplied || '', 'hex');
  const b = Buffer.from(expected, 'hex');
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

module.exports = { createStateCookie, clearStateCookie, consumeState, TTL };
