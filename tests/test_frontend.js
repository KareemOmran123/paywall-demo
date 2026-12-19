// Run the page's actual inline script against a small DOM and mocked HTTP responses.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {test} = require("node:test");
const vm = require("node:vm");

const html = readFileSync(join(__dirname, "..", "public", "index.html"), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const file = {name: "sample.json"};
const indexProduct = {name: "Index Fragmentation Analysis", description: "Index example",
    version: 2, code: "fragmentation", price_minor: 5000, currency: "USD"};
const securityProduct = {name: "Database Security Assessment", description: "Permissions example",
    version: 1, code: "security", price_minor: 5000, currency: "USD"};
const catalog = {categories: [
    {name: "Performance", products: [indexProduct]},
    {name: "Security", products: [securityProduct]}
]};

function reply(status, data) {
    return {status, ok: status === 200, json: async () => data};
}

async function page(customer = 1001, pending = {}, hash = "", data = catalog, landing = null) {
    const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"([^>]*)>/g)].map(
        ([, id, attributes]) => [id, {
            hidden: attributes.includes("hidden"), style: {}, textContent: "",
            focus() {},
            replaceChildren(...children) { this.children = children; }
        }]
    ));
    const calls = [];
    const reports = landing?.reports || [];
    const location = {hash, pathname: landing ? "/checkout-return" : "/",
        assign(url) { this.redirect = url; }};
    const downloads = [];
    let issued = 0;
    const context = vm.createContext({
        window: {location, history: {replaceState(_a, _b, path) { location.hash = path === "/" ? "" : path; }}},
        document: {
            getElementById: id => elements[id],
            createElement: tag => ({
                tag, children: [], setAttribute(name, value) { this[name] = value; },
                append(...nodes) { this.children.push(...nodes); },
                click() { downloads.push(this.download); }
            })
        },
        URL: {createObjectURL: () => "blob:example"},
        customer,
        crypto: {randomUUID: () => String(++issued)},
        setTimeout() {}, // Suppress the next scheduled poll.
        async fetch(path, options) {
            if (path === "/api/catalog") {
                assert.equal(options.method, "GET");
                return reply(200, data);
            }
            if (path === "/api/account") return context.accountError || reply(200, {
                customer_id: context.customer, email: context.customer + "@example.com"
            });
            if (path === "/api/status") return context.customer
                ? reply(200, {reports, diagnostic_exists: true, customer_id: context.customer})
                : reply(401, {error: "Sign in."});
            if (path === "/api/auth/pending") return reply(200, pending);
            assert.equal(options.headers["X-Demo-Action"], "explicit");
            calls.push({path, body: options.body, key: options.headers["Idempotency-Key"], headers: options.headers});
            return context.respond(path);
        },
        respond: landing?.respond || (() => reply(200, {}))
    });
    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return {
        context, calls, reports, elements, location, downloads,
        select() {
            if (elements.selection.hidden) context.selectProduct(indexProduct);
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


function assertSelected(elements, id) {
    assert.equal(elements.reportId.textContent, id);
    const selected = elements.reportList.children.filter(row => row["aria-pressed"] === "true");
    assert.equal(selected.length, 1);
    assert.ok(selected[0].children[1].textContent.endsWith(id.slice(0, 8)));
}

const reportId = "12345678-1234-4321-a321-123456789012";
const locked = {report_id: reportId, created_at: "2026-01-01", health_score: 70,
    product_name: "Original repair", diagnostic_version: 1, price_minor: 3199, currency: "USD",
    files: {repair: "available", upload: "available"}, purchasable: true, paid: false,
    seconds_remaining: 12, expiry_duration_seconds: 60, provider: "stripe", payment_status: "unpaid"};
const open = {...locked, reserved: true, purchasable: false, seconds_remaining: 0, payment_status: "open"};
const hosted = "https://checkout.stripe.com/c/pay/fictional";

test("purchase uses snapshot price, disables during request and redirects once without inspecting URL", async () => {
    const {context, elements, reports, calls, location} = await page();
    reports.push(locked);
    await context.selectReport(reportId);
    assert.equal(elements.payButton.textContent, "Purchase Repair — USD 31.99");
    assert.equal(elements.timer.textContent, "00:12");
    assert.match(html, /No real money/);
    let finish;
    context.respond = () => new Promise(resolve => { finish = resolve; });
    const request = context.pay();
    await context.pay();
    assert.equal(elements.payButton.disabled, true);
    assert.match(elements.checkoutMessage.textContent, /Opening Stripe/);
    assert.equal(calls.filter(c => c.path.endsWith("/checkout")).length, 1);
    assert.equal(calls.at(-1).body, undefined);
    finish(reply(200, {url: hosted}));
    await request;
    assert.equal(location.redirect, hosted);
    assert.doesNotMatch(elements.response.textContent, /fictional/);
    assertSelected(elements, reportId);
});

test("return restores the right report, pending stays locked and backend confirmation enables download", async () => {
    const reports = [{...locked, report_id: "newest"}, open];
    const {context, elements, location, calls} = await page(1001, {}, "#success/" + reportId, catalog, {reports});
    assert.equal(location.hash, "");
    assertSelected(elements, reportId);
    assert.match(elements.reportStatus.textContent, /pending/);
    assert.equal(elements.access.textContent, "Denied");
    assert.equal(elements.downloadButton.hidden, true);
    assert.equal(elements.countdown.hidden, true);
    assert.match(elements.payButton.textContent, /Resume/);
    assert.equal(calls.length, 0);
    reports[1] = {...open, payment_status: "processing"};
    await context.poll();
    assert.equal(elements.payButton.disabled, true);
    reports[1] = {...open, paid: true, reserved: false, payment_status: "succeeded"};
    await context.poll();
    assert.equal(elements.downloadButton.hidden, false);
    assert.equal(elements.payButton.disabled, true);
    assert.match(elements.checkoutMessage.textContent, /confirmed/);
    assert.equal(elements.access.textContent, "Granted");
});

test("success fragment alone cannot unlock an expired unpaid report", async () => {
    const reports = [{...locked, seconds_remaining: 0, purchasable: false}];
    const {elements, calls} = await page(1001, {}, "#success/" + reportId, catalog, {reports});
    assert.match(elements.reportStatus.textContent, /expired/);
    assert.equal(elements.downloadButton.hidden, true);
    assert.equal(elements.payButton.disabled, true);
    assert.equal(calls.length, 0);
});

test("cancellation sends the matching request key and observes backend eligibility", async () => {
    const key = "abcdefab-1234-4321-b123-123456789012";
    const {elements, calls} = await page(1001, {}, "#cancel/" + reportId + "/" + key, catalog, {
        reports: [open], respond: () => reply(200, {...locked, payment_status: "cancelled"})
    });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].path, "/api/reports/" + reportId + "/cancel");
    assert.equal(calls[0].key, key);
    assert.match(elements.reportStatus.textContent, /cancelled/);
    assert.equal(elements.payButton.disabled, false);
    assert.equal(elements.countdown.hidden, false);
});

test("Stripe error keeps report selection and recovery state", async () => {
    const reports = [open];
    const {context, elements, location} = await page(1001, {}, "#success/" + reportId, catalog, {reports});
    context.respond = () => {
        reports[0] = {...open, payment_status: "uncertain"};
        return reply(503, {error: "Stripe unavailable"});
    };
    await context.pay();
    assert.match(elements.checkoutMessage.textContent, /Stripe unavailable/);
    assert.match(elements.storageMessage.textContent, /protected/);
    assertSelected(elements, reportId);
    assert.equal(elements.payButton.disabled, true);
    assert.equal(location.redirect, undefined);
});

test("legacy paid history and new purchases have distinct provider labels", async () => {
    const reports = [{...locked, provider: "simulated", paid: true, purchasable: false}];
    const {elements} = await page(1001, {}, "", catalog, {reports});
    assert.match(elements.provider.textContent, /Legacy/);
    assert.equal(elements.downloadButton.hidden, false);
    assert.equal(elements.payButton.disabled, true);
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
    assertSelected(elements, "first");
    assert.equal(elements.reportList.children.length, 1);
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
    context.showSignIn();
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
        reports.push({report_id: "purchase", created_at: "2026-01-01", paid: true,
            product_name: "Earlier purchase", diagnostic_version: 1, price_minor: 5000, currency: "USD"});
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
    assertSelected(elements, "purchase");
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

test("public catalog selection survives verification and sends the selected contract", async () => {
    const {elements, context, calls, select, location, downloads} = await page(null);
    assert.equal(elements.browse.hidden, false);
    assert.equal(elements.signIn.hidden, true);
    assert.equal(elements.workflow.hidden, true);
    assert.deepEqual(Array.from(elements.catalog.children, card => card.children[0].textContent),
        ["Performance", "Security"]);
    const security = elements.catalog.children[1].children[1];
    assert.equal(security.children[0].textContent, securityProduct.name);
    security.children.at(-1).onclick();
    assert.equal(elements.signIn.hidden, false);
    assert.equal(location.hash, "#security-v1");
    assert.equal(elements.productName.textContent, securityProduct.name);
    assert.match(elements.productTerms.textContent, /Version 1 · Repair USD 50\.00/);
    await context.downloadDiagnostic();
    await select();
    assert.equal(calls.length, 0);
    elements.email.value = "first@example.com";
    context.respond = () => reply(200, {expires_in: 600, resend_in: 60});
    await context.requestCode();
    elements.code.value = "001234";
    context.respond = () => { context.customer = 1001; return reply(200, {authenticated: true}); };
    await context.verifyCode();
    assert.equal(elements.workflow.hidden, false);
    assert.equal(elements.diagnosticActions.hidden, false);
    assert.equal(elements.productName.textContent, securityProduct.name);
    assert.equal(elements.diagnosticName.textContent, "security-v1.sql");
    context.respond = () => ({...reply(200, {}), blob: async () => ({})});
    await context.downloadDiagnostic();
    assert.deepEqual(downloads, ["security-v1.sql"]);
    context.respond = () => reply(503, {error: "Retry."});
    await select();
    await context.sendUpload();
    assert.equal(calls[4].key, calls[5].key);
    for (const call of calls.slice(3)) {
        assert.equal(call.headers["X-Diagnostic-Product"], "security");
        assert.equal(call.headers["X-Diagnostic-Version"], "1");
    }
});

test("reload restores a current public selection and rejects an obsolete fragment", async () => {
    const pending = {email: "first@example.com", expires_in: 15, resend_in: 0};
    const restored = await page(null, pending, "#security-v1");
    assert.equal(restored.elements.productName.textContent, securityProduct.name);
    assert.equal(restored.elements.codeForm.hidden, false);
    const stale = await page(1001, {}, "#security-v9");
    assert.equal(stale.elements.diagnosticActions.hidden, true);
    assert.match(stale.elements.catalogStatus.textContent, /unavailable/);
    await stale.context.downloadDiagnostic();
    assert.equal(stale.calls.length, 0);
    assert.equal(stale.location.hash, "");
});

test("switching products clears the retry and retains independently priced history", async () => {
    const {context, elements, reports, calls, select} = await page();
    reports.push({report_id: "old", product_name: "Retired product", diagnostic_version: 3,
        created_at: "2026-01-01", purchasable: true, price_minor: 1234, currency: "USD",
        seconds_remaining: 21, expiry_duration_seconds: 60});
    context.respond = () => reply(503, {error: "Unavailable."});
    await select();
    assert.equal(elements.retry.hidden, false);
    assert.match(elements.uploadMessage.textContent, /Changing products clears this retry/);
    await context.changeProduct();
    assert.equal(elements.retry.hidden, true);
    await context.sendUpload();
    assert.equal(calls.length, 1);
    context.selectProduct(securityProduct);
    assert.equal(elements.signIn.hidden, true);
    assert.equal(elements.diagnosticActions.hidden, false);
    assert.equal(elements.reportList.children.length, 1);
    assert.match(elements.reportList.children[0].children[0].textContent, /Retired product v3/);
    context.respond = () => reply(200, {});
    await context.selectReport("old");
    assert.equal(elements.reportTitle.textContent, "Retired product");
    assert.match(elements.payButton.textContent, /USD 12\.34/);
    assert.match(elements.productTerms.textContent, /USD 50\.00/);
    assert.equal(elements.payButton.disabled, false);
    await select();
    assert.equal(calls.at(-1).headers["X-Diagnostic-Product"], "security");
    assert.equal(calls.at(-1).headers["X-Demo-Customer"], "1001");
});

test("catalog text is inert and a third product needs no frontend changes", async () => {
    const item = {...indexProduct, code: "audit", name: "<em>Fictional audit</em>", price_minor: 1};
    const {elements, calls} = await page(null, {}, "", {categories: [{name: "Audit", products: [item]}]});
    const card = elements.catalog.children[0].children[1];
    assert.equal(card.children[0].textContent, item.name);
    card.children.at(-1).onclick();
    assert.equal(elements.productName.textContent, item.name);
    assert.match(elements.productTerms.textContent, /USD 0\.01/);
    assert.equal(calls.length, 0);
    assert.doesNotMatch(script, /innerHTML|insertAdjacentHTML|localStorage|sessionStorage|document\.cookie/);
});

test("dashboard shows verified identity and clears report details after logout", async () => {
    const {elements, context, reports} = await page();
    assert.match(elements.verifiedEmail.textContent, /1001@example.com/);
    assert.match(elements.historyStatus.textContent, /No reports/);
    reports.push({...locked, health_score: 78, product_name: "Example", diagnostic_version: 2},
        {...open, report_id: "other", product_name: "Security", health_score: 40});
    await context.poll();
    const [first, second] = elements.reportList.children;
    assert.match(first.children[0].textContent, /Example v2/);
    assert.match(first.children[2].textContent, /78.*USD/);
    assert.match(second.children[0].textContent, /Security.*Pending/);
    await second.onclick();
    assertSelected(elements, "other");
    assert.match(elements.payButton.textContent, /Resume/);
    context.customer = null;
    await context.poll();
    assert.equal(elements.verifiedEmail.textContent, "");
    assert.equal(elements.reportList.children.length, 0);
});

test("expired dashboard entry keeps the score and denies checkout and download", async () => {
    const {context, reports, elements} = await page();
    reports.push({...locked, seconds_remaining: 0, health_score: 40, purchasable: false});
    await context.poll();
    const [entry] = elements.reportList.children;
    assert.match(entry.children[0].textContent, /Expired/);
    await entry.onclick();
    assert.equal(elements.payButton.disabled, true);
    assert.equal(elements.downloadButton.hidden, true);
    assert.equal(elements.score.textContent, "40/100");
});

test("failed account switch clears prior identity and reports and shows recovery guidance", async () => {
    const {context, elements} = await page();
    context.customer = 1002;
    context.accountError = reply(503, {error: "Unavailable"});
    await context.poll();
    assert.equal(elements.verifiedEmail.textContent, "");
    assert.equal(elements.workflow.hidden, true);
    assert.match(elements.authMessage.textContent, /Reload/);
});

test("long history uses only cards and scrolls to the selected historical purchase", async () => {
    const {context, elements, reports, calls} = await page();
    reports.push(...Array.from({length: 6}, (_, i) => ({...locked, report_id: "item-" + i})));
    reports.push({...locked, report_id: "legacy", paid: true, provider: "simulated", purchasable: false});
    await context.poll();
    assert.doesNotMatch(html, /<select\b[^>]*id="history"/i);
    assert.equal(elements.reportList.children.length, 7);
    let alignment;
    elements.reportStatus.scrollIntoView = options => { alignment = options.block; };
    await elements.reportList.children[6].onclick();
    assert.equal(calls.at(-1).path, "/api/reports/legacy/select");
    assert.equal(alignment, "center");
    assertSelected(elements, "legacy");
    assert.equal(elements.downloadButton.hidden, false);
    await context.poll();
    assertSelected(elements, "legacy");
    await elements.reportList.children[0].onclick();
    assertSelected(elements, "item-0");
    assert.equal(elements.downloadButton.hidden, true);
});

test("preview hides technical panels without changing customer access", async () => {
    const {context, elements, calls} = await page(null);
    for (const value of ["preview", "development"]) {
        context.setPresentation(value);
        assert.equal(elements.inspector.hidden, value === "preview");
        assert.equal(elements.technicalDetails.hidden, value === "preview");
        assert.equal(elements.workflow.hidden, true);
        assert.equal(elements.browse.hidden, false);
    }
    assert.equal(calls.length, 0);
});

test("local view switch and operator forms create a category and publish a draft", async () => {
    const {context, elements, calls} = await page();
    const panel = readFileSync(join(__dirname, "..", "public", "admin.html"), "utf8");
    for (const [, id] of panel.matchAll(/id="([^"]+)"/g)) elements[id] = {};
    elements.operatorCards = {
        replaceChildren() { this.children = []; },
        append(child) { this.children.push(child); }
    };
    const data = {categories: [{code: "audit", name: "Audit", active: true}],
        products: [indexProduct], versions: [{product_code: "fragmentation", version: 3,
            evaluator: "fragmentation-v1", active: false, published: false}], settings: {}, running: {}};
    const customerFetch = context.fetch;
    context.fetch = async (path, options) => {
        if (path !== "/api/admin") return customerFetch(path, options);
        if (!options) return reply(200, data);
        assert.equal(options.headers["X-Demo-Action"], "explicit");
        calls.push(JSON.parse(options.body));
        return reply(200, {saved: true});
    };
    vm.runInContext(panel.match(/<script>([\s\S]*?)<\/script>/)[1], context);
    await context.showOperator(true);
    assert.equal(elements.customerView.hidden, true);
    assert.equal(elements.operatorPanel.hidden, false);
    const descendants = node => [node, ...node.children.flatMap(descendants)];
    async function submit(title, inputs) {
        const form = descendants(elements.operatorCards).find(node =>
            node.tag === "form" && node.children.some(c => c.tag === "button" && c.textContent === title));
        form.elements = descendants(form).filter(c => c.name);
        for (const input of form.elements) {
            input.value = inputs[input.name];
            input.valueAsNumber = Number(input.value);
        }
        await form.onsubmit({preventDefault() {}});
    }
    const category = {code: "third", name: "Third", display_order: 3, description: ""};
    await submit("Create category", category);
    await submit("Publish reviewed draft", {});
    assert.deepEqual(calls, [{action: "create_category", ...category},
        {action: "publish", code: "fragmentation", version: 3}]);
    await context.showOperator(false);
    assert.equal(elements.customerView.hidden, false);
    assert.equal(elements.operatorPanel.hidden, true);
});
