// Run the page's actual inline script against a small DOM and mocked HTTP responses.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

const html = readFileSync(join(__dirname, "..", "public", "index.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const file = {name: "sample.json"};

function reply(status, data) {
    return {status, ok: status === 200, json: async () => data};
}

async function page() {
    const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"([^>]*)>/g)].map(
        ([, id, attributes]) => [id, {
            hidden: attributes.includes("hidden"), style: {}, textContent: "",
            replaceChildren(...children) { this.children = children; }
        }]
    ));
    const calls = [];
    const reports = [];
    let issued = 0;
    const context = vm.createContext({
        document: {getElementById: id => elements[id]},
        Option: class {},
        crypto: {randomUUID: () => String(++issued)},
        setTimeout() {}, // Suppress the next scheduled poll.
        async fetch(path, options) {
            if (path === "/api/status") return reply(200, {reports, diagnostic_exists: true});
            calls.push({path, body: options.body, key: options.headers["Idempotency-Key"]});
            return context.respond(path);
        },
        respond: () => reply(200, {})
    });
    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return {
        context, calls, reports, elements,
        select() {
            elements.outputFile.files = [file];
            return context.uploadFile();
        }
    };
}

test("guest outage preserves the selection and key through retry", async () => {
    const {context, calls, elements, select} = await page();
    context.respond = () => reply(503, {error: "Service unavailable."});
    await select();
    assert.equal(elements.retry.hidden, false);
    assert.deepEqual(calls.map(c => c.path), ["/api/guest"]);
    context.respond = () => reply(200, {report_id: "first", message: "Report saved."});
    await context.sendUpload();
    assert.equal(calls[2].body, file);
    assert.equal(calls[2].key, "1");
    assert.equal(elements.retry.hidden, true);
    assert.equal(elements.uploadMessage.textContent, "Report saved.");
});

test("lost acceptance reply reuses the original request and selects one report", async () => {
    const {context, calls, elements, reports, select} = await page();
    context.respond = path => {
        if (path === "/api/guest") return reply(200, {});
        if (!reports.length) {
            reports.push({report_id: "first", created_at: "2026-01-01", health_score: 70});
            throw new TypeError("network error");
        }
        return reply(200, {report_id: "first", message: "Report saved."});
    };
    await select();
    assert.equal(elements.retry.hidden, false);
    await context.sendUpload();
    const uploads = calls.filter(c => c.path === "/api/upload");
    assert.equal(uploads.length, 2);
    assert.equal(uploads[0].key, "1");
    assert.equal(uploads[1].key, uploads[0].key);
    assert.equal(uploads[1].body, file);
    assert.equal(elements.history.value, "first");
    assert.equal(elements.history.children.length, 2); // Prompt plus one report.
    assert.equal(elements.retry.hidden, true);
});

for (const status of [400, 409, 413, 415]) {
    test("terminal HTTP " + status + " clears retry and offers another selection", async () => {
        const {context, calls, elements, select} = await page();
        context.respond = path => path === "/api/guest" ? reply(200, {}) : reply(status, {error: "Rejected."});
        await select();
        assert.equal(elements.retry.hidden, true);
        assert.match(elements.uploadMessage.textContent, /select another/);
        await context.sendUpload();
        assert.equal(calls.length, 2);
        await select();
        assert.equal(calls[3].key, "2");
    });
}

test("New Diagnostic clears pending data even when the server is offline", async () => {
    const {context, calls, elements, select} = await page();
    context.respond = () => { throw new TypeError("offline"); };
    await select();
    assert.equal(elements.retry.hidden, false);
    await context.newDiagnostic();
    assert.equal(elements.retry.hidden, true);
    await context.sendUpload();
    assert.deepEqual(calls.map(c => c.path), ["/api/guest", "/api/reset"]);
});
