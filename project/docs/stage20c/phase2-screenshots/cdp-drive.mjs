// Minimal CDP driver using Node 22 built-in WebSocket.
const base = 'http://127.0.0.1:9223';

async function listPages() {
  const r = await fetch(base + '/json');
  return r.json();
}

async function newTab(url) {
  const r = await fetch(base + '/json/new?' + encodeURIComponent(url), { method: 'PUT' });
  return r.json();
}

class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.events = [];
    this.ready = new Promise((resolve, reject) => {
      this.ws.onopen = resolve;
      this.ws.onerror = reject;
    });
    this.ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(JSON.stringify(msg.error)));
        else resolve(msg.result);
      } else if (msg.method) {
        this.events.push(msg);
      }
    };
  }
  async send(method, params = {}) {
    await this.ready;
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async evaluate(expression, awaitPromise = true) {
    const res = await this.send('Runtime.evaluate', { expression, awaitPromise, returnByValue: true });
    if (res.exceptionDetails) throw new Error(JSON.stringify(res.exceptionDetails));
    return res.result.value;
  }
  close() { this.ws.close(); }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitFor(cdp, expr, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const v = await cdp.evaluate(expr);
      if (v) return v;
    } catch {}
    await sleep(200);
  }
  throw new Error('timeout waiting for ' + expr);
}

async function main() {
  const tab = await newTab('http://127.0.0.1:8000/');
  const cdp = new CDP(tab.webSocketDebuggerUrl);
  await cdp.send('Page.enable');
  await cdp.send('Runtime.enable');
  await cdp.send('DOM.enable');
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  await cdp.send('Page.navigate', { url: 'http://127.0.0.1:8000/' });
  await sleep(1500);
  console.log('title:', await cdp.evaluate('document.title'));
  console.log('body:', (await cdp.evaluate('document.body.innerText')).slice(0, 200));
  // register user through API from page context is easier: use page fetch with csrf
  const user = 'e2e_avatar_' + Date.now();
  const reg = await cdp.evaluate(`(async () => {
    await fetch('/api/auth/csrf', {credentials:'include'});
    const token = document.cookie.split('; ').find(c=>c.startsWith('csrf_token='))?.split('=')[1];
    const r = await fetch('/api/auth/register', {method:'POST', credentials:'include', headers:{'Content-Type':'application/json','X-CSRF-Token': token}, body: JSON.stringify({username: '${user}', password: 'correct-horse-9'})});
    return {status: r.status, body: await r.text()};
  })()`);
  console.log('register:', reg.status);
  // reload to enter app
  await cdp.send('Page.navigate', { url: 'http://127.0.0.1:8000/' });
  await sleep(2000);
  console.log('after login body:', (await cdp.evaluate('document.body.innerText')).slice(0, 80));
  // click 我的形象 tab
  await cdp.evaluate(`(() => { const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='我的形象'); b && b.click(); return !!b; })()`);
  await sleep(1200);
  console.log('avatar page:', (await cdp.evaluate('document.body.innerText')).slice(0, 300));
  const shot = await cdp.send('Page.captureScreenshot', { format: 'png' });
  require_fs_write('/home/pyt/projects/cloth/project/docs/stage20c/phase2-screenshots/01-upload-page.png', shot.data);
  // upload file via DOM.setFileInputFiles
  const doc = await cdp.send('DOM.getDocument', { depth: -1 });
  const q = await cdp.send('DOM.querySelector', { nodeId: doc.root.nodeId, selector: 'input[aria-label="选择正面全身照片"]' });
  console.log('input node:', q.nodeId);
  await cdp.send('DOM.setFileInputFiles', { nodeId: q.nodeId, files: ['C:\\\\Users\\\\21808\\\\AppData\\\\Local\\\\Temp\\\\aiw_test_front.jpg'] });
  await sleep(1000);
  console.log('draft preview visible:', await cdp.evaluate(`!!document.querySelector('img[alt="正面全身照片本地预览"]')`));
  const shot2 = await cdp.send('Page.captureScreenshot', { format: 'png' });
  require_fs_write('/home/pyt/projects/cloth/project/docs/stage20c/phase2-screenshots/02-local-preview.png', shot2.data);
  // click upload button
  await cdp.evaluate(`(() => { const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='上传照片'); b && b.click(); return !!b; })()`);
  await waitFor(cdp, `!!document.querySelector('img[alt="正面全身照片（已保存）"]')`, 15000);
  await sleep(400);
  console.log('saved photo visible:', await cdp.evaluate(`!!document.querySelector('img[alt="正面全身照片（已保存）"]')`));
  console.log('notice:', await cdp.evaluate(`document.querySelector('.notice')?.textContent`));
  await cdp.evaluate(`document.querySelector('.avatar-upload-grid')?.scrollIntoView({block:'center'})`);
  await sleep(300);
  const shot3 = await cdp.send('Page.captureScreenshot', { format: 'png' });
  require_fs_write('/home/pyt/projects/cloth/project/docs/stage20c/phase2-screenshots/03-saved-card.png', shot3.data);
  // click quality panel button
  await cdp.evaluate(`(() => { const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='查看质量检查'); b && b.click(); return !!b; })()`);
  await sleep(500);
  console.log('quality panel:', await cdp.evaluate(`document.querySelector('.avatar-quality-panel')?.innerText?.slice(0,300)`));
  await cdp.evaluate(`document.querySelector('.avatar-quality-panel')?.scrollIntoView({block:'start'})`);
  await sleep(300);
  const shot4 = await cdp.send('Page.captureScreenshot', { format: 'png' });
  require_fs_write('/home/pyt/projects/cloth/project/docs/stage20c/phase2-screenshots/04-quality-panel.png', shot4.data);
  // reload page and verify persistence
  await cdp.send('Page.reload');
  await sleep(1800);
  await cdp.evaluate(`(() => { const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='我的形象'); b && b.click(); return !!b; })()`);
  await sleep(1200);
  const persisted = await cdp.evaluate(`!!document.querySelector('img[alt="正面全身照片（已保存）"]')`);
  console.log('persisted after reload:', persisted);
  const shot5 = await cdp.send('Page.captureScreenshot', { format: 'png' });
  require_fs_write('/home/pyt/projects/cloth/project/docs/stage20c/phase2-screenshots/05-after-reload.png', shot5.data);
  // mobile viewport screenshot
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await sleep(500);
  const shot6 = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true });
  require_fs_write('/home/pyt/projects/cloth/project/docs/stage20c/phase2-screenshots/06-mobile.png', shot6.data);
  await cdp.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  // delete photo
  await cdp.evaluate(`(() => { const b=[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='删除'); b && b.click(); return !!b; })()`);
  await waitFor(cdp, `!document.querySelector('img[alt="正面全身照片（已保存）"]')`, 10000);
  console.log('after delete notice:', await cdp.evaluate(`document.querySelector('.notice')?.textContent`));
  const shot7 = await cdp.send('Page.captureScreenshot', { format: 'png' });
  require_fs_write('/home/pyt/projects/cloth/project/docs/stage20c/phase2-screenshots/07-after-delete.png', shot7.data);
  // check API list empty
  const apiList = await cdp.evaluate(`(async () => { const r = await fetch('/api/avatars/photos', {credentials:'include'}); return {status:r.status, body: await r.text()}; })()`);
  console.log('api list after delete:', apiList.status, apiList.body.slice(0, 100));
  cdp.close();
  return {user};
}

import fs from 'node:fs';
function require_fs_write(path, b64) {
  fs.writeFileSync(path, Buffer.from(b64, 'base64'));
}
main().then(r => { console.log('DONE', JSON.stringify(r)); process.exit(0); }).catch(e => { console.error('ERR', e); process.exit(1); });
