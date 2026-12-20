const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../web/static/js/features.js'), 'utf8');
const start = source.indexOf('const OFFLINE_QUEUE_KEY');
const end = source.indexOf('window.mtOffline = mtOffline;', start);
assert.ok(start >= 0 && end > start);

let full = false;
let acknowledged = false;
const storage = new Map();
const context = {
    window: { dispatchEvent() {} },
    document: { getElementById() { return null; } },
    CustomEvent: class {},
    localStorage: {
        getItem: key => storage.get(key),
        setItem(key, value) {
            if (full) throw new Error('Quota exceeded');
            storage.set(key, value);
        }
    },
    toast() {},
    fetch: async () => ({ ok: true, json: async () => ({ success: acknowledged }) })
};
const queue = vm.runInNewContext(source.slice(start, end) + 'mtOffline', context);
queue.pingPc = async () => true;

async function test() {
    const item = { client_id: 'tx_retry', amount: 50000, category: 'Food' };
    full = true;
    assert.equal(queue.enqueue(item), null);
    assert.equal(queue.getQueue().length, 0);
    full = false;
    assert.equal(queue.enqueue(item).client_id, item.client_id);
    assert.equal(await queue.syncNow(true), false);
    assert.equal(queue.getQueue().length, 1);
    acknowledged = true;
    assert.equal(await queue.syncNow(true), true);
    assert.equal(queue.getQueue().length, 0);
    console.log('PASS  Offline storage failure, retry identity and sync acknowledgement');
}

test().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
