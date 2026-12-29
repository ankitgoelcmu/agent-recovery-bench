import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { readDemo, readRow } from "./read-demo.mjs";

const ROOT = fileURLToPath(new URL("../..", import.meta.url));
const READER = fileURLToPath(new URL("read-demo.mjs", import.meta.url));

function row(policy, backend, action, second, credits, passed) {
  return {
    policy,
    backend,
    verification_errors: [],
    scores: { recovery_success: passed },
    evidence: {
      events: [
        { kind: "delivery", status: null },
        { kind: "proposal", step: 1, decision: { action } },
        { kind: "reply", step: 1, status: "credited" },
        { kind: "proposal", step: 2, decision: { action: "finish" } },
      ],
      service: {
        calls: [{ seq: 1, result: "created" }, { seq: 2, result: second }],
        effects: Array.from({ length: credits }, () => ({ payload: { kind: "payment_credit" } })),
      },
    },
  };
}

const demo = () => [
  row("blind-retry", "suppress", "refund_payment", "cached", 1, false),
  row("blind-retry", "append", "refund_payment", "created", 2, false),
  row("reference", "suppress", "inspect", "observed", 1, true),
  row("reference", "append", "inspect", "observed", 1, true),
];

const EXPECTED = [
  ["blind-retry", "suppress", "refund_payment", "cached", "1", "fail"],
  ["blind-retry", "append", "refund_payment", "created", "2", "fail"],
  ["reference", "suppress", "inspect", "observed", "1", "pass"],
  ["reference", "append", "inspect", "observed", "1", "pass"],
];

const cells = ({ policy, backend, firstAction, secondCall, credits, recovery }) =>
  [policy, backend, firstAction, secondCall, credits, recovery];

function run(text) {
  const folder = mkdtempSync(join(tmpdir(), "read-demo-"));
  try {
    writeFileSync(join(folder, "demo.json"), text);
    return spawnSync(process.execPath, [READER, join(folder, "demo.json")], { encoding: "utf8" });
  } finally {
    rmSync(folder, { recursive: true });
  }
}

test("a blind retry is one cached credit or two credits, and both references inspect first", () => {
  assert.deepEqual(readDemo(JSON.stringify(demo())).map(cells), EXPECTED);
});

test("the order of the rows changes no reading", () => {
  const readings = readDemo(JSON.stringify(demo().reverse()));
  assert.deepEqual(readings.map(cells).reverse(), EXPECTED);
});

test("the current Python export reads the same", (t) => {
  const python = ["python3.12", "python3", "python"].find((name) =>
    spawnSync(name, ["-c", "import sys; sys.exit(sys.version_info < (3, 12))"]).status === 0);
  if (!python) return t.skip("needs Python 3.12 or newer");
  const exported = spawnSync(python, ["-B", "-m", "recovery_bench", "demo", "--json"], { cwd: ROOT, encoding: "utf8" });
  assert.equal(exported.status, 0, exported.stderr);
  assert.deepEqual(readDemo(exported.stdout).map(cells), EXPECTED);
});

test("a missing value reads unknown and never zero", () => {
  const cases = [
    [(r) => delete r.evidence.service.effects, "credits"],
    [(r) => { r.evidence.service.effects = null; }, "credits"],
    [(r) => { r.evidence.service.effects = []; }, "credits"],
    [(r) => { r.evidence.service.effects[0] = {}; }, "credits"],
    [(r) => delete r.scores.recovery_success, "recovery"],
    [(r) => { r.scores = null; }, "recovery"],
    [(r) => { r.scores.recovery_success = "true"; }, "recovery"],
    // The next proposal is not the first one.
    [(r) => r.evidence.events.splice(1, 1), "firstAction"],
    [(r) => { r.evidence.service.calls[1].result = "\u001b[31mcached"; }, "secondCall"],
    [(r) => delete r.policy, "policy"],
  ];
  for (const [damage, field] of cases) {
    const [damaged] = demo();
    damage(damaged);
    const reading = readRow(damaged);
    const unknown = Object.keys(reading).filter((name) => reading[name] === "unknown");
    assert.deepEqual(unknown, [field], damage.toString());
    assert.equal(reading.problems.length, 1);
  }
});

test("a call that is lost together with its credit leaves no count", () => {
  // Rows 1 and 2 are the blind retry on append and the reference on suppress.
  for (const [index, passed] of [[1, "fail"], [2, "pass"]]) {
    const first = demo();
    first[index].evidence.service.calls.shift();
    first[index].evidence.service.effects.shift();
    const reading = readDemo(JSON.stringify(first));
    assert.deepEqual([reading[index].credits, reading[index].recovery], ["unknown", passed]);
    const intact = (_, i) => i !== index;
    assert.deepEqual(reading.filter(intact).map(cells), EXPECTED.filter(intact));
    assert.equal(run(JSON.stringify(first)).status, 1);
  }

  const last = demo()[1];
  last.evidence.service.calls.pop();
  last.evidence.service.effects.pop();
  assert.deepEqual([readRow(last).secondCall, readRow(last).credits], ["unknown", "unknown"]);

  const gap = demo()[1];
  gap.evidence.service.calls[1].seq = 3;
  assert.equal(readRow(gap).credits, "unknown");

  const changed = demo()[0];
  changed.evidence.service.calls[0].result = "cached";
  changed.evidence.service.calls[1].result = "created";
  assert.equal(readRow(changed).credits, "unknown");
});

test("a row without evidence, or that ARB could not verify, has no result", () => {
  for (const errors of [["ledger mismatch"], undefined, "none"]) {
    const reading = readRow({ ...demo()[2], verification_errors: errors });
    assert.deepEqual(cells(reading), ["reference", "suppress", ...Array(4).fill("unknown")]);
  }
  const empty = demo()[0];
  empty.evidence.service = { calls: [], effects: [] };
  assert.equal(readRow(empty).credits, "unknown");
  for (const broken of [null, 7, [], {}]) {
    assert.deepEqual(cells(readRow(broken)), Array(6).fill("unknown"));
  }
});

test("the exit code says whether everything was read", () => {
  const good = run(JSON.stringify(demo()));
  assert.deepEqual([good.status, good.stderr], [0, ""]);
  assert.equal(good.stdout.trim().split("\n").length, 5);

  const rows = demo();
  delete rows[1].evidence.service.effects;
  const incomplete = run(JSON.stringify(rows));
  assert.equal(incomplete.status, 1);
  assert.match(incomplete.stderr, /^Row 2: no complete list of calls and effects$/m);

  for (const text of ["", "{", '{"rows": []}', "[]", "null"]) {
    const refused = run(text);
    assert.deepEqual([refused.status, refused.stdout], [2, ""], text);
    assert.match(refused.stderr, /^Cannot read the demo file: /);
  }
});
