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
  arch: process.arch,
  versions: { electron: process.versions.electron, chrome: process.versions.chrome },
  windowControl: (action) => ipcRenderer.send('windcros:window-control', String(action)),
  updateDiscordRpc: (enabled, payload) => ipcRenderer.invoke('windcros:discord-rpc', !!enabled, payload),
  getAppVersion: () => ipcRenderer.invoke('windcros:app-version'),
  downloadUpdate: (url) => ipcRenderer.invoke('windcros:download-update', url),
  syncPermissions: (defaults, sites) => ipcRenderer.send('windcros:sync-permissions', defaults, sites),
  onDownloadEvent: (callback) => subscribe('windcros:download', callback),
  onOpenUrl: (callback) => subscribe('windcros:open-url', callback),
  onUpdateProgress: (callback) => subscribe('windcros:update-progress', callback),

  // -------- Windcros Plugin Store (browser-side) --------
  pluginApi: {
    storeGetCatalog: () => ipcRenderer.invoke('windcros:plugins:store-list'),
    pluginInstall: (entry) => ipcRenderer.invoke('windcros:plugins:install', entry),
    pluginUninstall: (id) => ipcRenderer.invoke('windcros:plugins:uninstall', id),
    pluginSetEnabled: (id, enabled) => ipcRenderer.invoke('windcros:plugins:set-enabled', id, enabled),
    pluginListInstalled: () => ipcRenderer.invoke('windcros:plugins:installed'),
    pluginCheckUpdates: () => ipcRenderer.invoke('windcros:plugins:check-updates'),
    onPluginStatus: (callback) => subscribe('windcros:plugins:status', callback),
    onPluginNotify: (callback) => subscribe('windcros:plugin-notify', callback),
  },
});
