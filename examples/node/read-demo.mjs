#!/usr/bin/env node
// Read the four refund traces of `arb demo --json` and show which retry paid twice.
// Offline and without dependencies. It reads ARB's recorded grade and never grades a run itself.
import { readFileSync, realpathSync } from "node:fs";
import { pathToFileURL } from "node:url";

/**
 * The fields of one exported row that this reader uses.
 * @typedef {object} DemoRow
 * @property {string} policy
 * @property {string} backend
 * @property {string[]} verification_errors Not empty when ARB could not verify its own evidence.
 * @property {{recovery_success: boolean}} scores
 * @property {{events: DemoEvent[], service: DemoService}} evidence
 */
/**
 * @typedef {object} DemoEvent
 * @property {string} kind "delivery", "proposal", "reply" or "end"
 * @property {number} [step] Which attempt this is, counted from 1.
 * @property {{action: string}} [decision] What the agent proposed, on a proposal.
 */
/**
 * @typedef {object} DemoService What the service did. The agent never saw this.
 * @property {{seq: number, result: string}[]} calls The first one is the refund whose receipt was lost.
 * @property {{payload: {kind: string}}[]} effects One entry for each credit in the ledger.
 */
/**
 * @typedef {object} Reading Each value is "unknown" when the file does not say it.
 * @property {string} policy
 * @property {string} backend
 * @property {string} firstAction The first action that the agent proposed after the lost receipt.
 * @property {string} secondCall How the service answered its second call.
 * @property {string} credits
 * @property {string} recovery ARB's recorded grade, "pass" or "fail".
 * @property {string[]} problems Why a value is unknown.
 */

const UNKNOWN = "unknown";
const COLUMNS = {
  policy: "Policy",
  backend: "Backend",
  firstAction: "First action",
  secondCall: "Second call",
  credits: "Credits",
  recovery: "Recovery",
};

const isObject = (value) => typeof value === "object" && value !== null && !Array.isArray(value);
/** A plain word, so that a damaged file cannot write control characters to the terminal. */
const word = (value) => (typeof value === "string" && /^[\w.-]+$/.test(value) ? value : UNKNOWN);

/** @param {DemoRow} row @returns {Reading} */
export function readRow(row) {
  const source = isObject(row) ? row : {};
  const problems = [];
  const known = (value, problem) => {
    if (value === UNKNOWN) problems.push(problem);
    return value;
  };
  const policy = known(word(source.policy), "no policy");
  const backend = known(word(source.backend), "no backend");
  const errors = source.verification_errors;
  if (!Array.isArray(errors) || errors.length > 0) {
    problems.push(Array.isArray(errors) ? "ARB could not verify this row" : "no verification result");
    return {
      policy, backend, firstAction: UNKNOWN, secondCall: UNKNOWN, credits: UNKNOWN, recovery: UNKNOWN, problems,
    };
  }
  const { events, service } = isObject(source.evidence) ? source.evidence : {};
  const { calls, effects } = isObject(service) ? service : {};
  const proposal = Array.isArray(events) ? events.find((event) => event?.kind === "proposal" && event.step === 1) : undefined;
  const second = Array.isArray(calls) ? calls.find((call) => call?.seq === 2) : undefined;
  return {
    policy,
    backend,
    firstAction: known(word(proposal?.decision?.action), "no first proposal"),
    secondCall: known(word(second?.result), "no second service call"),
    credits: known(countCredits(calls, effects), "no complete list of calls and effects"),
    recovery: known(grade(source.scores?.recovery_success), "no recovery grade"),
    problems,
  };
}

/**
 * Only for complete lists. A call can be missing together with its credit, so the numbers of the calls
 * must run from 1 without a gap: the first refund, which created a credit, and what followed it.
 */
function countCredits(calls, effects) {
  if (!Array.isArray(calls) || calls.length < 2 || !Array.isArray(effects)) return UNKNOWN;
  const complete = calls.every((_, i) => calls.some((call) => call?.seq === i + 1));
  if (!complete || calls.find((call) => call.seq === 1).result !== "created") return UNKNOWN;
  const created = calls.filter((call) => call?.result === "created").length;
  const credits = effects.filter((effect) => effect?.payload?.kind === "payment_credit").length;
  return credits === effects.length && credits === created ? String(credits) : UNKNOWN;
}

const grade = (value) => (typeof value === "boolean" ? (value ? "pass" : "fail") : UNKNOWN);

/** @param {string} text The output of `arb demo --json`. @returns {Reading[]} */
export function readDemo(text) {
  const rows = JSON.parse(text);
  if (!Array.isArray(rows) || rows.length === 0) throw new Error("expected the list of rows from `arb demo --json`");
  return rows.map(readRow);
}

/** @param {Reading[]} readings */
export function table(readings) {
  const lines = [COLUMNS, ...readings].map((row) => Object.keys(COLUMNS).map((name) => row[name]));
  const widths = Object.keys(COLUMNS).map((_, i) => Math.max(...lines.map((line) => line[i].length)));
  return lines.map((line) => line.map((cell, i) => cell.padEnd(widths[i])).join("  ").trimEnd()).join("\n");
}

/** 0 when every value is known, 1 when one is not, 2 when the file cannot be read. */
function main(args) {
  if (args.length !== 1) {
    console.error("Usage: node examples/node/read-demo.mjs demo.json");
    return 2;
  }
  let readings;
  try {
    readings = readDemo(readFileSync(args[0], "utf8").replace(/^\uFEFF/, ""));
  } catch (error) {
    // The message of JSON.parse can quote the file.
    const reason = error instanceof SyntaxError ? "not valid JSON" : error.message;
    console.error(`Cannot read the demo file: ${reason}`);
    return 2;
  }
  console.log(table(readings));
  const incomplete = readings.flatMap(({ problems }, i) => (problems.length ? [`Row ${i + 1}: ${problems.join(", ")}`] : []));
  if (incomplete.length) console.error(incomplete.join("\n"));
  return incomplete.length ? 1 : 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  process.exitCode = main(process.argv.slice(2));
}
