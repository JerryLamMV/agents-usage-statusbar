import test from "node:test";
import assert from "node:assert/strict";
import { createMonitor, sessionTitle } from "../plugins/agents-usage-statusbar/ui/src/monitor.js";

function sample(id, speed = 71.23, source = "turn_official") {
  return { thread_id: id, revision: "rev-" + id, selection: { mode: "host" },
    metrics: { ttft_ms: 1234, ttft_source: source, tokens_per_second: speed } };
}

function fixture() {
  const doc = new EventTarget();
  const calls = [], views = [], errors = [], queue = [];
  let scheduled;
  const clock = {
    setTimeout(fn, ms) {
      assert.equal(scheduled, undefined);
      scheduled = { fn, ms };
      return scheduled;
    },
    clearTimeout(timer) { if (timer === scheduled) scheduled = undefined; },
  };
  const monitor = createMonitor({
    doc, clock,
    call(name, args, signal) {
      if (name === "list_sessions") return { sessions: [] };
      calls.push({ args, signal });
      assert.ok(queue.length);
      return queue.shift()();
    },
    display(data, sessions, selected) { views.push([data.thread_id, selected]); },
    loading() {}, failure(e) { errors.push(e.message); },
  });
  return { doc, calls, views, errors, queue, monitor,
    delay: () => scheduled?.ms,
    tick() { const t = scheduled; scheduled = undefined; return t.fn(); },
    async visibility(hidden) {
      doc.hidden = hidden;
      doc.dispatchEvent(new Event("visibilitychange"));
      await new Promise(resolve => setImmediate(resolve));
    },
  };
}

test("title labels estimates and preserves missing samples", () => {
  assert.equal(sessionTitle(sample("a")), "≈71.2 tok/s · TTFT 1.23s");
  assert.equal(sessionTitle(sample("b", 0, "request_estimate")), "≈0.0 tok/s · TTFT ≈1.23s");
  assert.equal(sessionTitle({metrics: {ttft_ms: 82, ttft_source:"turn_official"}}), "-- tok/s · TTFT 82ms");
  assert.equal(sessionTitle({}), "-- tok/s · TTFT --");
});

test("polls serially, skips unchanged views, slows while hidden and refreshes on return", async () => {
  const f = fixture();
  f.queue.push(() => sample("a"), () => ({thread_id:"a", unchanged:true}), () => sample("a", 50), () => sample("b", 28));
  await f.monitor.start();
  assert.equal(f.delay(), 3000);
  await f.tick();
  assert.deepEqual(f.calls[1].args, {if_revision:"rev-a"});
  assert.equal(f.views.length, 1);
  await f.visibility(true);
  assert.equal(f.delay(), 15000);
  await f.tick();
  assert.match(f.doc.title, /50.0 tok/);
  await f.visibility(false);
  assert.match(f.doc.title, /28.0 tok/);
  assert.equal(f.delay(), 3000);
  f.monitor.stop();
  await f.visibility(false);
  assert.equal(f.delay(), undefined);
  assert.deepEqual(f.errors, []);
});

test("late old thread response cannot overwrite a manual selection or restart timers", async () => {
  const f = fixture();
  let finish;
  f.queue.push(() => sample("a"), () => new Promise(resolve => {finish=resolve;}), () => sample("b",32), () => sample("c"));
  await f.monitor.start();
  const pending = f.tick();
  assert.equal(f.delay(), undefined);
  await f.monitor.select("b");
  assert.ok(f.calls[1].signal.aborted);
  finish(sample("a", 99));
  await pending;
  assert.match(f.doc.title, /32.0 tok/);
  assert.deepEqual(f.calls[2].args, {thread_id:"b"});
  await f.monitor.select("");
  assert.deepEqual(f.calls[3].args,{});
  assert.deepEqual(f.views, [["a",""],["b","b"],["c",""]]);
  assert.deepEqual(f.errors, []);
});

test("pin a fallback, reject a mismatch, retry without stale revision", async () => {
  const f = fixture();
  f.queue.push(() => ({...sample("a"), selection:{mode:"recent"}}), () => sample("b"), () => sample("a",66));
  await f.monitor.start();
  await f.tick();
  assert.equal(f.calls[1].args.thread_id, "a");
  assert.equal(f.errors.length, 1);
  assert.match(f.doc.title,/重试/);
  assert.equal(f.delay(), 6000);
  await f.tick();
  assert.deepEqual(f.calls[2].args, {thread_id:"a"});
  assert.match(f.doc.title,/66.0 tok/);
  assert.equal(f.delay(), 3000);
});

test("teardown discards pending result", async () => {
  const f = fixture();
  let finish;
  f.queue.push(() => sample("a"), () => new Promise(resolve => {finish=resolve;}));
  await f.monitor.start();
  const pending = f.tick();
  f.monitor.stop();
  finish(sample("b"));
  await pending;
  assert.equal(f.delay(), undefined);
  assert.equal(f.views.length,1);
});
