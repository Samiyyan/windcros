'use strict';
// POST /api/auth/github/logout — clear the session cookie.
const { clearCookieHeader } = require('../../../lib/session');

module.exports = async function handler(req, res) {
  res.setHeader('Set-Cookie', [clearCookieHeader()]);
  res.status(200).json({ ok: true });
};
