// ==UserScript==
// @name         Donor Dashboard - paired Firefox
// @namespace    local.donor-dashboard
// @version      1.0
// @match        https://myaccount.blood.ca/en/dashboard*
// @connect      127.0.0.1
// @grant        GM_xmlhttpRequest
// @grant        GM_getValue
// @grant        GM_setValue
// @noframes
// ==/UserScript==

(function () {
    "use strict";
    let last = "";
    let nextRefresh = Infinity;
    let pending = false;

    function send(path, data, done) {
        GM_xmlhttpRequest({
            method: "POST", url: "http://127.0.0.1:8090/" + path, data,
            headers: {"Content-Type": "text/plain;charset=UTF-8", "X-Donor-Import": "1"},
            anonymous: true, redirect: "error", timeout: 16000,
            onload(response) {
                pending = false;
                if (response.status === 200) done(JSON.parse(response.responseText));
                else console.warn("Donor import returned HTTP", response.status);
            },
            onerror: reset, onabort: reset, ontimeout: reset
        });
    }

    function reset() {
        pending = false;
    }

    function check() {
        if (pending || !/^\/en\/dashboard\/?$/.test(location.pathname)) return;
        const text = document.body.innerText;
        const rejected = /the\s+requested\s+url\s+was\s+rejected/i.test(text);
        const cards = rejected ? "" : collectCards(text);
        pending = true;
        if (cards && cards !== last) {
            send("capture", cards, result => {
                last = cards;
                nextRefresh = Date.now() + result.period * 1000;
                GM_setValue("refresh", result.refresh);
                check();
            });
            return;
        }
        const state = rejected ? "rejected" : cards ? "ready" : "empty";
        send("firefox-status", state, result => {
            if (state !== "ready") return;
            if (Date.now() >= nextRefresh || result.refresh !== GM_getValue("refresh", "")) {
                GM_setValue("refresh", result.refresh);
                location.reload();
            }
        });
    }

    check();
    setInterval(check, 30000);
})();
