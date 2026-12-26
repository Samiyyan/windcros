'use strict';
// POST /api/auth/github/logout — clear the session cookie.
const { destroySession, clearCookieHeader } = require('../../../lib/session');

module.exports = async function handler(req, res) {
  destroySession(req.headers.cookie);
  res.setHeader('Set-Cookie', [clearCookieHeader()]);
  res.status(200).json({ ok: true });
};