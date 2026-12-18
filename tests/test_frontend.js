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

async function page(customer = 1001, pending = {}) {
    const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"([^>]*)>/g)].map(
        ([, id, attributes]) => [id, {
            hidden: attributes.includes("hidden"), style: {}, textContent: "",
            focus() {},
            replaceChildren(...children) { this.children = children; }
        }]
    ));
    const calls = [];
    const reports = [];
    let issued = 0;
    const context = vm.createContext({
        document: {getElementById: id => elements[id]},
        customer,
        Option: class {},
        crypto: {randomUUID: () => String(++issued)},
        setTimeout() {}, // Suppress the next scheduled poll.
        async fetch(path, options) {
            if (path === "/api/status") return context.customer
                ? reply(200, {reports, diagnostic_exists: true, customer_id: context.customer})
                : reply(401, {error: "Sign in."});
            if (path === "/api/auth/pending") return reply(200, pending);
            assert.equal(options.headers["X-Demo-Action"], "explicit");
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

test("upload outage preserves the selection and key through retry", async () => {
    const {context, calls, elements, select} = await page();
    context.respond = () => reply(503, {error: "Service unavailable."});
    await select();
    assert.equal(elements.retry.hidden, false);
    assert.deepEqual(calls.map(c => c.path), ["/api/upload"]);
    context.respond = () => reply(200, {report_id: "first", message: "Report saved."});
    await context.sendUpload();
    assert.equal(calls[1].body, file);
    assert.equal(calls[1].key, "1");
    assert.equal(elements.retry.hidden, true);
    assert.equal(elements.uploadMessage.textContent, "Report saved.");
});

test("lost acceptance reply reuses the original request and selects one report", async () => {
    const {context, calls, elements, reports, select} = await page();
    context.respond = path => {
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
        context.respond = () => reply(status, {error: "Rejected."});
        await select();
        assert.equal(elements.retry.hidden, true);
        assert.match(elements.uploadMessage.textContent, /select another/);
        await context.sendUpload();
        assert.equal(calls.length, 1);
        await select();
        assert.equal(calls[1].key, "2");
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
    assert.deepEqual(calls.map(c => c.path), ["/api/upload", "/api/reset"]);
});

test("sign-in preserves leading zeros, suppresses double clicks and restores history", async () => {
    const {context, calls, elements, reports} = await page(null);
    assert.equal(elements.workflow.hidden, true);
    assert.equal(elements.requestButton.disabled, false);
    elements.email.value = "first@example.com";
    context.respond = path => path.endsWith("/request")
        ? reply(200, {expires_in: 600, resend_in: 60}) : reply(200, {});
    await Promise.all([context.requestCode(), context.requestCode()]);
    assert.equal(elements.resend.disabled, true);
    assert.match(elements.expiry.textContent, /Code expires/);
    await context.requestCode();
    assert.deepEqual(calls.map(c => c.path), ["/api/auth/start", "/api/auth/request"]);
    assert.equal(elements.codeForm.hidden, false);
    elements.code.value = "001234";
    context.respond = () => {
        context.customer = 1001;
        reports.push({report_id: "purchase", created_at: "2026-01-01", paid: true});
        return reply(200, {authenticated: true});
    };
    await Promise.all([context.verifyCode(), context.verifyCode()]);
    assert.equal(calls.length, 3);
    assert.equal(JSON.parse(calls[2].body).code, "001234");
    assert.equal(elements.code.value, "");
    assert.doesNotMatch(elements.response.textContent, /001234|example.com/);
    assert.equal(elements.signIn.hidden, true);
    assert.match(elements.identity.textContent, /1001/);
    assert.equal(elements.workflow.hidden, false);
    assert.equal(elements.history.value, "purchase");
    assert.doesNotMatch(script, /localStorage|sessionStorage|document\.cookie/);
});

test("restore pending request, change address, handle request and verification errors", async () => {
    const {context, elements} = await page(null, {
        email: "first@example.com", expires_in: 10, resend_in: 0, uncertain: true
    });
    assert.match(elements.authMessage.textContent, /uncertain/);
    assert.equal(elements.resend.disabled, false);
    context.respond = () => reply(400, {error: "Code invalid."});
    elements.code.value = "123456";
    await context.verifyCode();
    assert.equal(elements.code.value, "");
    assert.match(elements.authMessage.textContent, /invalid/);
    context.changeEmail();
    assert.equal(elements.emailForm.hidden, false);
    assert.equal(elements.codeForm.hidden, true);
    context.respond = () => reply(429, {error: "Try later."});
    await context.requestCode();
    assert.match(elements.authMessage.textContent, /Try later/);
    assert.equal(elements.requestButton.disabled, false);
    context.showCode({expires_in: 0, resend_in: 0});
    assert.equal(elements.verifyButton.disabled, true);
    assert.match(elements.expiry.textContent, /expired/);
});

for (const reason of ["logout", "expiry", "switch"]) {
    test(reason + " clears private results, inspector and pending uploads", async () => {
        const {context, elements, calls, select} = await page();
        context.respond = () => reply(503, {error: "Unavailable."});
        await select();
        assert.equal(elements.retry.hidden, false);
        elements.response.textContent = elements.results.textContent = "private";
        context.customer = reason === "switch" ? 1002 : null;
        context.respond = () => reply(200, {});
        if (reason === "logout") await context.signOut();
        else await context.poll();
        assert.equal(elements.workflow.hidden, reason !== "switch");
        assert.doesNotMatch(elements.response.textContent, /private/);
        assert.equal(elements.results.textContent, "");
        assert.equal(elements.retry.hidden, true);
        assert.doesNotMatch(elements.identity.textContent, /1001/);
        await context.sendUpload();
        assert.equal(calls.filter(c => c.path === "/api/upload").length, 1);
    });
}
