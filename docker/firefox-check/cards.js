function collectCards(text) {
    const heading = /^(?:my (?:hemoglobin level|bleed time|collection volume)|days until my next eligible (?:blood|plasma|platelets?) donation)$/i;
    const measurement = /^\d{1,5}(?::[0-5]\d)?(?:\s*(?:g\s*\/\s*l|ml|min(?:utes)?|s|sec|seconds))?$/i;
    const calendar = /\b(?:\d{4}-\d{2}-\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2},? \d{4}|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{4})\b/i;

    const lines = text.split(/\n/).map(line => line.trim()).filter(Boolean);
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
    return cards.join("\n");
}
