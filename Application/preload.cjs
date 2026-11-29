const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('magx', {
  ports: () => ipcRenderer.invoke('ports'),
  frame: subtractBaseline => ipcRenderer.invoke('frame', subtractBaseline),
  start: port => ipcRenderer.invoke('start', port),
  stop: () => ipcRenderer.invoke('stop'),
  rebaseline: () => ipcRenderer.invoke('rebaseline'),
});
