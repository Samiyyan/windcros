'use strict';

const { contextBridge, ipcRenderer } = require('electron');

const subscribe = (channel, callback) => {
  if (typeof callback !== 'function') return () => {};
  const listener = (_event, payload) => callback(payload);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.removeListener(channel, listener);
};

contextBridge.exposeInMainWorld('windcrosDesktop', {
  isElectron: true,
  platform: process.platform,
  versions: { electron: process.versions.electron, chrome: process.versions.chrome },
  windowControl: (action) => ipcRenderer.send('windcros:window-control', String(action)),
  updateDiscordRpc: (enabled, payload) => ipcRenderer.invoke('windcros:discord-rpc', !!enabled, payload),
  getAppVersion: () => ipcRenderer.invoke('windcros:app-version'),
  syncPermissions: (defaults, sites) => ipcRenderer.send('windcros:sync-permissions', defaults, sites),
  onDownloadEvent: (callback) => subscribe('windcros:download', callback),
  onOpenUrl: (callback) => subscribe('windcros:open-url', callback),
});
