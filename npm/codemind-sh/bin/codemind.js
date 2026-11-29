#!/usr/bin/env node
// Runs the prebuilt CodeMind program that npm installed for this platform.
"use strict";

const { spawn } = require("node:child_process");
const path = require("node:path");

const TARGETS = {
  "darwin-arm64": "codemind-sh-darwin-arm64",
  "darwin-x64": "codemind-sh-darwin-x64",
  "linux-arm64": "codemind-sh-linux-arm64",
  "linux-x64": "codemind-sh-linux-x64",
  "win32-x64": "@onixsolutions/codemind-sh-win32-x64",
};

function binaryPath() {
  const key = `${process.platform}-${process.arch}`;
  const pkg = TARGETS[key];
  if (!pkg) {
    throw new Error(
      `CodeMind has no prebuilt program for ${key}. Use "pip install codemind-sh" instead.`
    );
  }
  const exe = process.platform === "win32" ? "codemind.exe" : "codemind";
  try {
    return path.join(path.dirname(require.resolve(`${pkg}/package.json`)), "codemind", exe);
  } catch {
    throw new Error(
      `The package ${pkg} is missing. Reinstall without "--no-optional" / "--omit=optional".`
    );
  }
}

let exePath;
try {
  exePath = binaryPath();
} catch (err) {
  console.error(`codemind: ${err.message}`);
  process.exit(1);
}

const child = spawn(exePath, process.argv.slice(2), { stdio: "inherit" });
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(signal, () => child.kill(signal));
}
child.on("error", (err) => {
  console.error(`codemind: could not start ${exePath}: ${err.message}`);
  process.exit(1);
});
child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  else process.exit(code ?? 1);
});
