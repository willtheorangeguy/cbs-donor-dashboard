// ==UserScript==
// @name         Canadian Blood Services dashboard import
// @namespace    local.donor-dashboard
// @version      1.1
// @match        https://myaccount.blood.ca/en/dashboard*
// @connect      localhost
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_registerMenuCommand
// @grant        GM_xmlhttpRequest
// ==/UserScript==

(function () {
    "use strict";
    if (window.top !== window.self || !/^\/en\/dashboard\/?$/.test(location.pathname)) return;
    const heading = /^(?:my (?:hemoglobin level|bleed time|collection volume)|days until my next eligible (?:blood|plasma|platelets?) donation)$/i;
    const measurement = /^\d{1,5}(?::[0-5]\d)?(?:\s*(?:g\s*\/\s*l|ml|min(?:utes)?|s|sec|seconds))?$/i;
    const calendar = /\b(?:\d{4}-\d{2}-\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2},? \d{4}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{4})\b/i;
    let sent = "";
    let pending = false;
    let retryAfter = 0;
    let refreshTimer;
    function scheduleRefresh() {
        clearTimeout(refreshTimer);
        if (GM_getValue("refreshDaily", false) && sent) {
            refreshTimer = setTimeout(() => location.reload(), 24 * 60 * 60 * 1000);
        }
    }
    GM_registerMenuCommand("Toggle daily CBS page refresh", () => {
        const enabled = !GM_getValue("refreshDaily", false);
        GM_setValue("refreshDaily", enabled);
        scheduleRefresh();
        alert(enabled ? "Daily refresh enabled after a successful import." : "Daily refresh disabled.");
    });
    GM_registerMenuCommand("Connect this donor profile", () => {
        const token = prompt("Enter the local dashboard token for this CBS donor.");
        if (!token?.trim().startsWith("cbs_")) return;
        GM_setValue("token", token.trim());
        sent = "";
        retryAfter = 0;
        sync();
    });
    function sync() {
        const token = GM_getValue("token", "");
        if (!token || pending || Date.now() < retryAfter) return;
        const lines = document.body.innerText.split(/\n/).map(line => line.trim()).filter(Boolean);
        const cards = [];
        lines.forEach((line, index) => {
            if (!heading.test(line)) return;
            for (const entry of lines.slice(index + 1, index + 8)) {
                if (heading.test(entry) || /^view details/i.test(entry)) break;
                const value = /^my /i.test(line) ? entry.match(measurement) : entry.match(calendar);
                if (value) {
                    cards.push(line, value[0]);
                    break;
                }
            }
        });
        const data = cards.join("\n");
        if (!data || data === sent) return;
        pending = true;
        function finish() {
            pending = false;
            retryAfter = Date.now() + 60000;
        }
        GM_xmlhttpRequest({
            method: "POST", url: "http://localhost:8080/cbs/capture/",
            anonymous: true, redirect: "error", timeout: 10000, data,
            headers: {"Authorization": "Bearer " + token, "Content-Type": "text/plain;charset=UTF-8"},
            onload(response) {
                finish();
                if (response.status === 200) {
                    sent = data;
                    scheduleRefresh();
                } else console.warn("Donor dashboard import returned HTTP", response.status);
            },
            onerror: finish, ontimeout: finish, onabort: finish
        });
    }
    sync();
    setInterval(sync, 10000);
})();
