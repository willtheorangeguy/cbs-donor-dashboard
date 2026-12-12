const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const directory = path.resolve(__dirname, "../docker/firefox-check");
const script = ["import.user.js", "cards.js"].map(file =>
    fs.readFileSync(path.join(directory, file), "utf8")
).join("\n");
const cards = "My hemoglobin level\n142 g/L\nDays until my next eligible blood donation\nMonday, January 4, 2027";

function start(text, pathname = "/en/dashboard", failFirst = false) {
    let tick;
    let reloads = 0;
    let refresh = "";
    let now = 1000;
    const requests = [];
    const values = {};
    const page = {
        Date: {now: () => now},
        document: {body: {innerText: text}},
        location: {pathname, reload() { reloads++; }},
        setInterval(callback) { tick = callback; },
        GM_getValue(key, fallback) { return values[key] ?? fallback; },
        GM_setValue(key, value) { values[key] = value; },
        GM_xmlhttpRequest(request) {
            assert.equal(request.headers["X-Donor-Import"], "1");
            requests.push([new URL(request.url).pathname, request.data]);
            if (failFirst && requests.length === 1) {
                request.ontimeout();
                return;
            }
            request.onload({status: 200, responseText: JSON.stringify({period: 86400, refresh})});
        },
    };
    vm.runInNewContext(script, page);
    return {
        requests, tick,
        reloadCount: () => reloads,
        advance(seconds) { now += seconds * 1000; },
        requestRefresh() { refresh = "new"; },
    };
}

test("imports visible cards and deduplicates unchanged readings", () => {
    const worker = start(cards);
    worker.tick();
    assert.deepEqual(worker.requests, [
        ["/capture", "My hemoglobin level\n142 g/L\nDays until my next eligible blood donation\nJanuary 4, 2027"],
        ["/firefox-status", "ready"],
        ["/firefox-status", "ready"],
    ]);
});

test("reloads once for a requested refresh and again when the daily interval elapses", () => {
    const worker = start(cards);
    worker.requestRefresh();
    worker.tick();
    worker.tick();
    assert.equal(worker.reloadCount(), 1);
    worker.advance(86400);
    worker.tick();
    assert.equal(worker.reloadCount(), 2);
});

test("a rejection cannot send or reload cards", () => {
    const worker = start("The requested URL was rejected.\n" + cards);
    worker.requestRefresh();
    worker.tick();
    assert.deepEqual(worker.requests, [["/firefox-status", "rejected"], ["/firefox-status", "rejected"]]);
    assert.equal(worker.reloadCount(), 0);
});

test("a timeout allows a later import and the login path sends nothing", () => {
    const worker = start(cards, "/en/dashboard", true);
    worker.tick();
    assert.deepEqual(worker.requests.map(([route]) => route), ["/capture", "/capture", "/firefox-status"]);
    assert.deepEqual(start(cards, "/en/user/login").requests, []);
});
