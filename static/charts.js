const DAY_MS = 24 * 60 * 60 * 1000;
const readingNumber = new Intl.NumberFormat("en-CA");
const readingDate = new Intl.DateTimeFormat("en-CA", {
    dateStyle: "medium",
    timeZone: "UTC",
});
const axisDate = new Intl.DateTimeFormat("en-CA", {
    month: "short",
    day: "numeric",
    year: "2-digit",
    timeZone: "UTC",
});

function valueTicks(low, high) {
    const margin = low === high ? Math.max(1, high * 0.04) : (high - low) * 0.12;
    const lower = Math.max(0, low - margin);
    const upper = high + margin;
    const roughStep = Math.max(1, (upper - lower) / 4);
    const magnitude = 10 ** Math.floor(Math.log10(roughStep));
    const step = [1, 2, 5, 10].map(factor => factor * magnitude).find(value => value >= roughStep);
    const first = Math.floor(lower / step) * step;
    const last = Math.ceil(upper / step) * step;
    const ticks = [];
    for (let value = first; value <= last; value += step) ticks.push(value);
    return ticks;
}

function formatValue(value, unit) {
    if (unit === "min:sec") {
        return Math.floor(value / 60) + ":" + String(value % 60).padStart(2, "0");
    }
    return readingNumber.format(value);
}

function renderChart(container, data) {
    const canvas = container.querySelector("canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const points = data.map(point => ({ ...point, timestamp: Date.parse(point.date + "T00:00:00Z") }));
    const readings = points.filter(point => point.value !== null);
    const unit = container.dataset.unit;
    const plot = canvas.parentElement;
    const controls = container.querySelector(".chart-controls");
    const detail = container.querySelector(".chart-reading");
    const earlier = controls.querySelector("[data-reading-step='-1']");
    const later = controls.querySelector("[data-reading-step='1']");
    const chartColor = getComputedStyle(container).getPropertyValue("--trend-color").trim();
    const labelsColor = getComputedStyle(container).getPropertyValue("--muted").trim();
    const gridColor = getComputedStyle(container).getPropertyValue("--line").trim();
    const values = readings.map(point => point.value);
    const ticks = valueTicks(Math.min(...values), Math.max(...values));
    const low = ticks[0];
    const high = ticks.at(-1);
    const start = points[0].timestamp;
    const days = Math.round((points.at(-1).timestamp - start) / DAY_MS);
    let selected = readings.length - 1;
    let hitAreas = [];

    function draw() {
        const width = plot.clientWidth;
        const height = plot.clientHeight;
        if (!width || !height) return;
        const ratio = window.devicePixelRatio || 1;
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
        ctx.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
        ctx.font = "12px system-ui, sans-serif";
        const left = Math.max(...ticks.map(value => ctx.measureText(formatValue(value, unit)).width)) + 14;
        const right = width - 11;
        const top = 12;
        const bottom = height - 27;
        if (right <= left) return;
        const x = timestamp => days
            ? left + (timestamp - start) / (days * DAY_MS) * (right - left)
            : (left + right) / 2;
        const y = value => bottom - (value - low) / (high - low) * (bottom - top);

        ctx.textBaseline = "middle";
        ctx.textAlign = "right";
        ctx.fillStyle = labelsColor;
        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 1;
        for (const tick of ticks) {
            const lineY = y(tick);
            ctx.fillText(formatValue(tick, unit), left - 8, lineY);
            ctx.beginPath();
            ctx.moveTo(left, lineY);
            ctx.lineTo(right, lineY);
            ctx.stroke();
        }

        const labelIntervals = Math.min(days, Math.max(1, Math.floor((right - left) / 110)));
        for (let index = 0; index <= labelIntervals; index++) {
            const offset = labelIntervals ? Math.round(index / labelIntervals * days) : 0;
            const timestamp = start + offset * DAY_MS;
            ctx.textAlign = !days ? "center" : index === 0 ? "left" : index === labelIntervals ? "right" : "center";
            ctx.fillText(axisDate.format(timestamp), x(timestamp), bottom + 15);
        }

        ctx.lineWidth = 2;
        ctx.strokeStyle = chartColor;
        ctx.beginPath();
        let segment = false;
        for (const point of points) {
            if (point.value === null) {
                segment = false;
                continue;
            }
            const pointX = x(point.timestamp);
            const pointY = y(point.value);
            if (segment) ctx.lineTo(pointX, pointY);
            else ctx.moveTo(pointX, pointY);
            segment = true;
        }
        ctx.stroke();

        hitAreas = readings.map(point => ({ x: x(point.timestamp), y: y(point.value) }));
        ctx.fillStyle = chartColor;
        for (const point of hitAreas) {
            ctx.beginPath();
            ctx.arc(point.x, point.y, 3, 0, 2 * Math.PI);
            ctx.fill();
        }

        const active = hitAreas[selected];
        ctx.beginPath();
        ctx.setLineDash([3, 4]);
        ctx.lineWidth = 1;
        ctx.moveTo(active.x, top);
        ctx.lineTo(active.x, bottom);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.fillStyle = "#fffdfb";
        ctx.beginPath();
        ctx.arc(active.x, active.y, 5, 0, 2 * Math.PI);
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.stroke();
    }

    function showReading(index) {
        selected = index;
        const reading = readings[index];
        const value = formatValue(reading.value, unit);
        const source = reading.source === "manual" ? "Manual" : "CBS";
        detail.textContent = [
            readingDate.format(reading.timestamp),
            unit === "min:sec" ? value : value + " " + unit,
            reading.type,
            source,
        ].filter(Boolean).join(" · ");
        // Keep focus on an arrow button when it reaches the end of the series.
        earlier.setAttribute("aria-disabled", String(index === 0));
        later.setAttribute("aria-disabled", String(index === readings.length - 1));
        draw();
    }

    function useNearestPoint(event) {
        const bounds = canvas.getBoundingClientRect();
        const x = event.clientX - bounds.left;
        const y = event.clientY - bounds.top;
        let nearby = -1;
        let distance = Infinity;
        for (const [index, point] of hitAreas.entries()) {
            const horizontal = Math.abs(point.x - x);
            // Horizontal distance is the main signal. Vertical distance resolves same-day readings.
            const score = horizontal * 2 + Math.abs(point.y - y);
            if (horizontal < 32 && score < distance) {
                distance = score;
                nearby = index;
            }
        }
        if (nearby >= 0 && nearby !== selected) showReading(nearby);
    }

    earlier.addEventListener("click", () => {
        if (selected > 0) showReading(selected - 1);
    });
    later.addEventListener("click", () => {
        if (selected < readings.length - 1) showReading(selected + 1);
    });
    canvas.addEventListener("pointermove", event => {
        if (event.pointerType === "mouse") useNearestPoint(event);
    });
    canvas.addEventListener("pointerdown", useNearestPoint);
    controls.hidden = false;
    container.classList.add("has-data");
    showReading(selected);
    new ResizeObserver(draw).observe(plot);
}

for (const container of document.querySelectorAll("[data-chart]")) {
    const data = document.getElementById(container.dataset.chart);
    if (data) renderChart(container, JSON.parse(data.textContent));
}
