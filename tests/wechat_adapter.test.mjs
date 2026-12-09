import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { atomicJson, confirmedToken, isAcpFailure, ownerMessage, validQr, validTokenData } from "../backend/wechat_runtime/adapter.mjs";

test("QR remains an HTTPS payload on the explicit host allowlist", () => {
  assert.equal(validQr("https://work.weixin.qq.com/qr/synthetic"), true);
  assert.equal(validQr("https://liteapp.weixin.qq.com/qr?code=synthetic"), true);
  for (const value of ["http://work.weixin.qq.com/qr", "javascript:alert(1)",
    "https://work.weixin.qq.com.evil.test/qr", "https://user@work.weixin.qq.com/qr",
    "https://liteapp.weixin.qq.com.evil.test/qr", "http://liteapp.weixin.qq.com/qr",
    "https://user@liteapp.weixin.qq.com/qr",
    "https://work.weixin.qq.com/qr\n", "https://example.test/qr", "x".repeat(4097), null]) {
    assert.equal(validQr(value), false);
  }
});

test("only the confirmed scanner identity enters ACP, including slash commands", () => {
  const message = { message_type: 1, from_user_id: "scanner", context_token: "synthetic",
    item_list: [{ type: 1, text_item: { text: "/acp-new" } }] };
  assert.equal(ownerMessage(message, "scanner"), true);
  assert.equal(ownerMessage(message, null), false);
  assert.equal(ownerMessage(message, "someone-else"), false);
  assert.equal(ownerMessage({ ...message, group_id: "group" }, "scanner"), false);
  assert.equal(ownerMessage({ ...message, message_type: 2 }, "scanner"), false);
  assert.equal(ownerMessage({ ...message, context_token: "" }, "scanner"), false);
});

test("login confirmation requires all fresh upstream confirmed-token fields", () => {
  const now = Date.now();
  const token = { token: "synthetic-token", userId: "scanner", accountId: "bot",
    baseUrl: "https://ilinkai.weixin.qq.com", savedAt: new Date(now).toISOString() };
  assert.equal(validTokenData(token, now - 1000, now), token);
  assert.equal(validTokenData(null, now, now), null);
  assert.equal(validTokenData({ ...token, token: "" }, now, now), null);
  assert.throws(() => validTokenData(token, now + 1000, now), /token_identity_invalid/);
  assert.throws(() => validTokenData({ ...token, baseUrl: "https://evil.test" }, now, now), /token_identity_invalid/);
  assert.throws(() => validTokenData({ ...token, savedAt: "not a time" }, now, now), /token_identity_invalid/);
});

test("ACP failures become a finite error code without retaining raw diagnostics", () => {
  assert.equal(isAcpFailure("[scanner] Agent prompt error: synthetic authentication failure"), true);
  assert.equal(isAcpFailure("[scanner] queue processing error: synthetic error"), true);
  assert.equal(isAcpFailure("Failed to handle message: synthetic error"), true);
  assert.equal(isAcpFailure("Message from scanner: [scanner] Agent prompt error: injected text"), false);
  assert.equal(isAcpFailure("[scanner] Agent done (end_turn), reply 20 chars"), false);
});

test("atomic state replacement never exposes token fields", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "wechat-adapter-test-"));
  const file = path.join(directory, "state.json");
  try {
    atomicJson(file, { outcome: "awaiting_scan", qr_generation: 1 });
    atomicJson(file, { outcome: "login_confirmed", qr_generation: 1 });
    assert.deepEqual(JSON.parse(fs.readFileSync(file, "utf8")), { outcome: "login_confirmed", qr_generation: 1 });
    assert.deepEqual(fs.readdirSync(directory), ["state.json"]);
  } finally {
    fs.rmSync(file, { force: true });
    fs.rmdirSync(directory);
  }
});

test("partial token writes are retried; linked or public tokens are rejected",
  { skip: process.platform === "win32" ? "POSIX permissions required" : false }, () => {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), "wechat-token-test-"));
    const file = path.join(directory, "token.json");
    const link = path.join(directory, "linked.json");
    try {
      assert.equal(confirmedToken(file, Date.now()), null);
      fs.writeFileSync(file, "{", { mode: 0o600 });
      assert.equal(confirmedToken(file, Date.now()), null);
      fs.symlinkSync(file, link);
      assert.throws(() => confirmedToken(link, Date.now()), /token_storage_invalid/);
      fs.chmodSync(file, 0o644);
      assert.throws(() => confirmedToken(file, Date.now()), /token_storage_invalid/);
    } finally {
      fs.rmSync(link, { force: true });
      fs.rmSync(file, { force: true });
      fs.rmdirSync(directory);
    }
  });

test("the locked release caps QR display, rotates codes and requires both confirmation signals",
  { skip: !process.env.WECHAT_TEST_RELEASE_DIR && "Requires the isolated npm release from the pinned lock" }, () => {
    const release = process.env.WECHAT_TEST_RELEASE_DIR;
    const adapter = path.join(release, "adapter-contract-test.mjs");
    fs.copyFileSync(new URL("../backend/wechat_runtime/adapter.mjs", import.meta.url), adapter);
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "wechat-npm-contract-"));
    try {
      for (const [scenario, outcome, error, generation] of [
        ["timeout", "expired", "login_timeout", 4],
        ["partial-token", "not_found", "login_result_invalid", 4],
        ["token-without-signal", "not_found", "login_result_invalid", 4],
        ["signal-without-valid-token", "not_found", "login_result_invalid", 2],
        ["confirmed", "login_confirmed", undefined, 2],
      ]) {
        const directory = path.join(root, scenario);
        fs.mkdirSync(directory);
        const manifest = path.join(directory, "manifest.json");
        fs.writeFileSync(manifest, JSON.stringify({
          resource_id: "test-resource", instance_id: "test-instance", remote_operation_id: "test-attempt",
          runtime_instance: "wctest", release_dir: release, work_dir: root,
          onboarding_deadline: (Date.now() + 600000) / 1000,
        }));
        const child = spawnSync(process.execPath, ["--input-type=module", "-e", `
          import assert from "node:assert/strict";
          import fs from "node:fs";
          import path from "node:path";
          import { pathToFileURL } from "node:url";
          const [entry, manifest, scenario] = process.argv.slice(2);
          const directory = path.dirname(manifest);
          const tokenFile = path.join(directory, "storage", "token.json");
          const readState = () => JSON.parse(fs.readFileSync(path.join(directory, "state.json"), "utf8"));
          const start = Date.now();
          let clock = start;
          let qr = 0;
          let polls = 0;
          Date.now = () => clock;
          if (process.platform === "win32") {
            const lstat = fs.lstatSync;
            fs.lstatSync = (file, ...args) => {
              const info = lstat(file, ...args);
              if (file === tokenFile && info?.isFile()) info.mode = 0o100600;
              return info;
            };
          }
          const json = (value) => new Response(JSON.stringify(value), { status: 200 });
          globalThis.fetch = async (url) => {
            const endpoint = new URL(url);
            assert.equal(endpoint.hostname, "ilinkai.weixin.qq.com");
            if (endpoint.pathname.endsWith("/get_bot_qrcode")) {
              qr++;
              if (qr === 2) {
                const state = readState();
                assert.equal(state.qr_generation, 2);
                assert.equal("qr_payload" in state, false);
              }
              return json({ qrcode: String(qr), qrcode_img_content: "https://liteapp.weixin.qq.com/test?code=" + qr });
            }
            if (endpoint.pathname.endsWith("/getupdates")) {
              assert(["confirmed", "signal-without-valid-token"].includes(scenario));
              if (scenario === "confirmed") {
                await new Promise((resolve) => setTimeout(resolve, 250));
                const state = readState();
                assert.equal(state.login_status, "confirmed");
                assert.equal(state.process_status, "running");
                assert(state.login_confirmed_at > 0);
                process.exit(0);
              }
              assert.equal(readState().login_status, "waiting");
              clock = start + 300000;
              return new Promise(() => {});
            }
            assert(endpoint.pathname.endsWith("/get_qrcode_status"));
            const state = readState();
            if (scenario === "confirmed" || scenario === "signal-without-valid-token") {
              if (++polls === 1) {
                assert.equal(state.valid_until, (start + 60000) / 1000);
                clock = start + 60000;
                return json({ status: "scaned" });
              }
              assert.equal(state.qr_generation, 2);
              assert.equal("qr_payload" in state, false);
              assert.equal(state.login_status, "waiting");
              return json({ status: "confirmed", ilink_bot_id: "fake-bot", ilink_user_id: "fake-user",
                bot_token: scenario === "confirmed" ? "fake-token" : "" });
            }
            assert.equal(state.qr_payload, "https://liteapp.weixin.qq.com/test?code=" + qr);
            assert.equal(state.valid_until, (qr === 1 ? start + 60000 : start + 300000) / 1000);
            if (qr === 1) {
              clock = start + 250000;
              return json({ status: "expired" });
            }
            assert.equal(state.qr_generation, 3);
            if (scenario === "partial-token") {
              fs.writeFileSync(tokenFile, "{", { mode: 0o600 });
            } else if (scenario === "token-without-signal") {
              fs.writeFileSync(tokenFile, JSON.stringify({
                token: "fake-token", userId: "fake-user", accountId: "fake-bot",
                baseUrl: "https://ilinkai.weixin.qq.com", savedAt: new Date(clock).toISOString(),
              }), { mode: 0o600 });
            }
            clock = start + 300000;
            return json({ status: "wait" });
          };
          const { runAdapter } = await import(pathToFileURL(entry).href);
          await runAdapter(manifest);
        `, "contract-test", adapter, manifest, scenario], {
          encoding: "utf8", timeout: 8000, env: { ...process.env, WECHAT_ACP_TELEMETRY: "0" },
        });
        assert.equal(child.error, undefined);
        assert.equal(child.status, scenario === "confirmed" ? 0 : 1, child.stderr);
        const state = JSON.parse(fs.readFileSync(path.join(directory, "state.json"), "utf8"));
        assert.equal(state.outcome, outcome, child.stderr);
        assert.equal(state.error_code, error);
        assert.equal(state.qr_generation, generation);
        assert.equal("qr_payload" in state, false);
        assert(!JSON.stringify(state).includes("fake-token"));
      }
    } finally {
      fs.rmSync(adapter, { force: true });
      fs.rmSync(root, { recursive: true, force: true });
    }
  });
