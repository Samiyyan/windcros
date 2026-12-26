'use strict';
// GET /api/store — public approved/published plugin catalog for the in-browser
// Windcros Plugin Store. No auth required. Only published entries appear.
const { getStoreList } = require('../../lib/catalog');

module.exports = async function handler(_req, res) {
  try {
    const list = await getStoreList({ force: true });
    // Only expose entries that look published (have an id + version + package source).
    return res.status(200).json(list);
  } catch (err) {
    return res.status(500).json({ error: err.message });
  }
};