import { app, BrowserWindow, ipcMain } from 'electron';
import { fileURLToPath } from 'node:url';
import { Capture } from './capture.js';

const capture = new Capture(process.argv.includes('--demo'));
let window, quitting = false;
ipcMain.handle('ports', () => capture.ports());
ipcMain.handle('frame', (_, subtractBaseline) => capture.snapshot(subtractBaseline !== false));
ipcMain.handle('start', (_, port) => capture.command('start', port));
ipcMain.handle('stop', () => capture.command('stop'));
ipcMain.handle('rebaseline', () => capture.command('rebaseline'));

app.whenReady().then(async () => {
  window = new BrowserWindow({
    title: 'MAGX 磁场阵列', width: 1280, height: 840, minWidth: 620, minHeight: 520,
    autoHideMenuBar: true,
    webPreferences: {
      preload: fileURLToPath(new URL('./preload.cjs', import.meta.url)),
      contextIsolation: true, nodeIntegration: false, sandbox: true,
    },
  });
  window.on('closed', () => { window = null; });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', event => event.preventDefault());
  await window.loadFile(fileURLToPath(new URL('./index.html', import.meta.url)));
}).catch(error => {
  console.error(error);
  app.quit();
});
app.on('window-all-closed', () => app.quit());
app.on('before-quit', event => {
  if (quitting) return;
  event.preventDefault();
  capture.command('stop').finally(() => { quitting = true; app.quit(); });
});
