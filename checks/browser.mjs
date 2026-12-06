import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

async function until(predicate, description) {
  for (let attempt = 0; attempt < 100; attempt++) {
    if (await predicate()) return;
    await delay(70);
  }
  throw new Error('Timed out: ' + description);
}

async function connect(child) {
  let info = '';
  let failure;
  child.stderr.on('data', chunk => { info += chunk; });
  child.once('error', error => { failure = error; });
  await until(() => {
    if (failure) throw failure;
    return info.includes('DevTools listening on ws://127.0.0.1:');
  }, 'local browser started');
  const port = /DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/.exec(info)[1];
  const tabs = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
  const socket = new WebSocket(tabs.find(item => item.type === 'page').webSocketDebuggerUrl);
  await once(socket, 'open');
  let sequence = 0;
  const pending = new Map();
  socket.addEventListener('message', event => {
    const result = JSON.parse(event.data);
    if (pending.has(result.id)) pending.get(result.id)(result);
  });
  async function send(method, params = {}) {
    const id = ++sequence;
    let timer;
    const reply = await new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(new Error('Browser request timed out: ' + method)), 8_000);
      pending.set(id, resolve);
      socket.send(JSON.stringify({ id, method, params }));
    }).finally(() => {
      clearTimeout(timer);
      pending.delete(id);
    });
    if (reply.error) throw new Error(reply.error.message);
    return reply.result;
  }
  return {
    close: () => socket.close(), send,
    async evaluate(action) {
      const outcome = await send('Runtime.evaluate', {
        expression: '(' + action.toString() + ')()', returnByValue: true, awaitPromise: true,
      });
      if (outcome.exceptionDetails) throw new Error(outcome.exceptionDetails.exception?.description ?? outcome.exceptionDetails.text);
      return outcome.result.value;
    },
  };
}

const directory = await mkdtemp(join(tmpdir(), 'practiceturn-browser-'));
const command = process.platform === 'win32' ? 'py' : 'python';
const argumentsBefore = process.platform === 'win32' ? ['-3.12'] : [];
const server = spawn(command, [...argumentsBefore, '-B', '-u', '-m', 'practiceturn.server', '--port', '0',
  '--db', join(directory, 'rehearsals.sqlite')], { stdio: ['ignore', 'pipe', 'pipe'] });
let stdout = '', serverLog = '';
server.stdout.on('data', chunk => { stdout += chunk; });
server.stderr.on('data', chunk => { serverLog += chunk; });
const serverClosed = new Promise(resolve => server.once('close', resolve));
let browser, closed, page;
try {
  await until(() => stdout.includes('PracticeTurn:'), 'Python startup');
  const origin = stdout.trim().split(' ').at(-1);
  browser = spawn(process.env.CHROMIUM_BIN ?? 'chromium', [
    '--headless', '--disable-gpu', '--remote-debugging-port=0',
    '--remote-debugging-address=127.0.0.1', '--window-size=1190,1000',
    '--user-data-dir=' + join(directory, 'profile'), 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });
  closed = new Promise(resolve => browser.once('close', resolve));
  page = await connect(browser);
  const evaluate = page.evaluate;
  await page.send('Page.navigate', { url: origin });
  await until(() => evaluate(() => !!document.querySelector('#role option')), 'rehearsal role choices');
  await evaluate(() => {
    window.panel = document.querySelector('#production');
    window.section = value => document.querySelector('[data-production="' + value + '"]').click();
    window.press = caption => [...panel.querySelectorAll('button')].find(btn => btn.textContent === caption).click();
    window.write = (caption, value) => {
      const label = [...panel.querySelectorAll('label')].find(item => item.firstChild.nodeValue === caption);
      const field = label.querySelector('input,textarea,select');
      field.value = value;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.dispatchEvent(new Event('change', { bubbles: true }));
    };
    window.has = word => panel.textContent.includes(word);
    const role = document.querySelector('#role');
    role.value = '灯塔员';
    document.querySelector('#setup button').click();
  });
  await until(() => evaluate(() => !document.querySelector('#desk').hidden), 'working rehearsal starts');
  await evaluate(() => {
    document.querySelector('#reading').value = '灯还亮吗';
    document.querySelector('#suggest').click();
  });
  await until(() => evaluate(() => !!document.querySelector('#matches button')), 'local suggestion reaches page');
  await evaluate(() => document.querySelector('#matches button').click());
  await until(() => evaluate(() => document.querySelector('#review').textContent.includes('亮')), 'actor event displayed in actual review');
  await evaluate(() => section('stage'));
  await until(() => evaluate(() => !!panel.querySelector('svg')), 'stage file loads');
  await evaluate(() => {
    write('名称', '试拍站位');
    write('横向 X m', 4.5);
    write('纵深 Y m', 3);
    press('登记地标');
    write('台词', 'lamp-in');
    press('登记走位');
    press('保存舞台图');
  });
  await until(() => evaluate(() => has('试拍站位') && has('估算移动')), 'saved marker and walking path');
  await evaluate(() => { press('关闭'); section('camera'); press('检查机位'); });
  await until(() => evaluate(() => has('试拍站位') && has('可入镜')), 'camera reads the saved stage');
  assert.ok(await evaluate(() => !!panel.querySelector('svg[aria-label="排练试拍机位覆盖图"]')));
  await evaluate(() => { press('下载可打印的试拍交接单'); });
  await until(() => evaluate(() => has('交接单可以打印')), 'camera handoff from revisioned stage');
  await evaluate(() => { press('关闭'); section('props'); });
  await until(() => evaluate(() => has('道具与柜位') && !!panel.querySelector('.production-value')), 'initialized stock');
  await evaluate(() => {
    write('编号', 'trial-rope');
    write('道具名', '试排用绳');
    write('柜位', '现场侧柜');
    write('总数量', 4);
    press('登记道具');
  });
  await until(() => evaluate(() => has('试排用绳') && has('现场侧柜')), 'persisted prop from page');
  await evaluate(() => { press('关闭'); section('calls'); });
  await until(() => evaluate(() => !!panel.querySelector('fieldset input')), 'cast loaded for call');
  await evaluate(() => { write('地点', '现场排练厅'); press('登记排练'); });
  await until(() => evaluate(() => !!panel.querySelector('tbody') && has('现场排练厅')), 'saved production call');
  await evaluate(() => { press('关闭'); section('reading'); });
  await until(() => evaluate(() => !!panel.querySelector('.reading-chart li')), 'reading time chart from actual script');
  console.log('PracticeTurn Edge scenarios PASS: actual cue, stage, camera export, stock, calls and reading estimates');
} catch (error) {
  if (page) console.error(await page.evaluate(() => document.body.innerText));
  if (serverLog) console.error(serverLog);
  throw error;
} finally {
  page?.close();
  if (browser) { browser.kill(); await closed; }
  server.kill();
  await serverClosed;
  await rm(directory, { recursive: true, force: true, maxRetries: 6, retryDelay: 250 });
}
