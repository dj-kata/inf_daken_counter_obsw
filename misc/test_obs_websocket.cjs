// Run without a browser: node --test misc/test_obs_websocket.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function loadView(name) {
    const sockets = [];
    const timers = new Set();
    function schedule(callback, delay, repeat) {
        const timer = {callback, delay, repeat};
        timers.add(timer);
        return timer;
    }
    const location = {hostname: 'absolute', search: ''};
    const context = {
        URLSearchParams, location, console: {log() {}, error() {}},
        window: {location, addEventListener() {}},
        document: {documentElement: {}, getElementById: () => ({replaceChildren() {}})},
        getComputedStyle: () => ({getPropertyValue: () => ''}),
        setTimeout: (fn, ms) => schedule(fn, ms, false),
        setInterval: (fn, ms) => schedule(fn, ms, true),
        clearTimeout: timer => timers.delete(timer),
        clearInterval: timer => timers.delete(timer),
        WebSocket: class {
            constructor(url) { this.url = url; sockets.push(this); }
            send() {}
        }
    };
    vm.createContext(context);
    const source = fs.readFileSync(path.join(__dirname, '../template', name + '.html'), 'utf8');
    for (const match of source.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) {
        vm.runInContext(match[1], context, {filename: name});
    }
    // Most views start on DOMContentLoaded, the rival view starts immediately.
    if (!sockets.length) context.connectWebSocket();
    function retryTick() {
        for (const timer of [...timers]) {
            if (timer.delay !== 3000) continue;
            if (!timer.repeat) timers.delete(timer);
            timer.callback();
        }
    }
    return {sockets, retryTick};
}

for (const name of ['graph', 'option', 'history_cursong', 'today_result', 'today_receipt',
    'today_stats', 'rival', 'v2/history_cursong', 'v2/today_result', 'v2/today_result_for_score',
    'result_rival_images']) {
    test(name + ' waits for the current WebSocket attempt before retrying', () => {
        const {sockets, retryTick} = loadView(name);
        assert.equal(new URL(sockets[0].url).host, '127.0.0.1:8767');
        const expected = {
            rival: 'history_cursong', result_rival_images: 'rival_images',
            today_result: 'today_updates', today_receipt: 'today_updates',
            today_result_for_score: 'today_updates'
        };
        const view = name.split('/').pop();
        assert.equal(new URL(sockets[0].url).searchParams.get('topics'), expected[view] || view);
        sockets[0].onclose();
        retryTick();
        assert.equal(sockets.length, 2);
        // OBS can leave the handshake pending for many retry periods while the app is down.
        for (let i = 0; i < 100; i++) retryTick();
        assert.equal(sockets.length, 2);
        sockets[1].onclose();
        retryTick();
        assert.equal(sockets.length, 3);
        sockets[2].onopen?.();
        retryTick();
        assert.equal(sockets.length, 3);
    });
}
