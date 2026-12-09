import RFB from "./vendor/novnc/core/rfb.js";

const viewer = document.querySelector("#browser-viewer");
const status = document.querySelector("#browser-status");
let connection;
let timer;
let latest = {};
let dialTimer;

function openBrowser() {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    connection = new RFB(viewer, scheme + "//" + location.host + viewer.dataset.socket);
    connection.scaleViewport = true;
    connection.addEventListener("connect", () => {
        status.textContent = "Sign in on the Canadian Blood Services page.";
    });
    connection.addEventListener("disconnect", () => {
        connection = null;
        if (!latest.browser_ready) return;
        status.textContent = "Waiting for the private CBS browser.";
        clearTimeout(dialTimer);
        dialTimer = setTimeout(() => {
            if (!connection && latest.browser_ready) openBrowser();
        }, 2000);
    });
}

async function poll() {
    try {
        const response = await fetch(viewer.dataset.status, { cache: "no-store" });
        if (!response.ok || response.redirected) {
            status.textContent = "This browser session is no longer available. Return to the overview.";
            clearTimeout(dialTimer);
            if (connection) connection.disconnect();
            return;
        }
        latest = await response.json();
        if (latest.browser_ready && !connection && !dialTimer) openBrowser();
        if (["done", "failed", "cancelled"].includes(latest.job)) {
            clearTimeout(dialTimer);
            if (connection) connection.disconnect();
            status.textContent = latest.detail || (latest.job === "done" ? "CBS data synced. Return to the overview." : "The browser session ended.");
            return;
        }
        if (!latest.browser_ready && latest.job === "running") {
            status.textContent = connection ? "Importing your CBS data." : "Preparing the browser or importing your CBS data.";
        }
    } catch {
        status.textContent = "The app could not check the browser. Retrying.";
    }
    timer = setTimeout(poll, 1250);
}

window.addEventListener("pagehide", () => {
    clearTimeout(timer);
    clearTimeout(dialTimer);
    if (connection) connection.disconnect();
});
poll();
