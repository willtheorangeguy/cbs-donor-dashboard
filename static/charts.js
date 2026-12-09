function renderChart(container, points) {
    const canvas = container.querySelector("canvas");
    const series = points.filter(point => point.value !== null);
    if (!series.length) return;
    container.classList.add("has-data");
    canvas.title = series.map(point => point.date + " · " + point.display).join("\n");
    const ctx = canvas.getContext("2d");

    function draw() {
        const width = container.clientWidth;
        const height = container.clientHeight;
        const ratio = window.devicePixelRatio || 1;
        if (!width || !height) return;
        canvas.width = width * ratio;
        canvas.height = height * ratio;
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        const values = series.map(point => point.value);
        const low = Math.min(...values);
        const high = Math.max(...values);
        const pad = 7;
        const day = value => Date.parse(value + "T00:00:00Z");
        const start = day(points[0].date);
        const span = day(points.at(-1).date) - start;
        const x = point => span ? pad + (day(point.date) - start) * (width - pad * 2) / span : width / 2;
        const y = value => high === low ? height / 2 : height - pad - (value - low) * (height - pad * 2) / (high - low);
        ctx.strokeStyle = "#eadedc";
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (const fraction of [0.2, 0.5, 0.8]) {
            ctx.moveTo(0, height * fraction);
            ctx.lineTo(width, height * fraction);
        }
        ctx.stroke();
        ctx.strokeStyle = "#b32d41";
        ctx.lineWidth = 2;
        let previous = false;
        ctx.beginPath();
        for (const point of points) {
            if (point.value === null) {
                previous = false;
                continue;
            }
            if (previous) ctx.lineTo(x(point), y(point.value));
            else ctx.moveTo(x(point), y(point.value));
            previous = true;
        }
        ctx.stroke();
        ctx.fillStyle = "#b32d41";
        for (const point of series) {
            ctx.beginPath();
            ctx.arc(x(point), y(point.value), 3, 0, Math.PI * 2);
            ctx.fill();
        }
    }
    new ResizeObserver(draw).observe(container);
    draw();
}

for (const container of document.querySelectorAll("[data-chart]")) {
    const data = document.getElementById(container.dataset.chart);
    if (data) renderChart(container, JSON.parse(data.textContent));
}
