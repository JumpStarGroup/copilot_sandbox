import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const QR_HOSTS = new Set(["work.weixin.qq.com", "wx2.qq.com", "weixin.qq.com", "liteapp.weixin.qq.com"]);
const QR_DISPLAY_MS = 60_000;

export function validQr(value) {
  if (typeof value !== "string" || Buffer.byteLength(value) > 4096 || /[\x00-\x20\x7f\\]/.test(value)) return false;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && QR_HOSTS.has(url.hostname) && !url.username && !url.password && !url.port;
  } catch {
    return false;
  }
}

export function confirmedToken(file, startedAt, now = Date.now()) {
  let stat;
  try {
    stat = fs.lstatSync(file);
  } catch (error) {
    if (error.code === "ENOENT") return null;
    throw error;
  }
  if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 16384 || (stat.mode & 0o077)) {
    throw new Error("token_storage_invalid");
  }
  let token;
  try {
    token = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (error) {
    if (error instanceof SyntaxError) return null; // Upstream writes token.json non-atomically.
    throw error;
  }
  return validTokenData(token, startedAt, now);
}

export function validTokenData(token, startedAt, now = Date.now()) {
  if (!token || typeof token !== "object" || ["token", "accountId", "userId", "baseUrl", "savedAt"].some((key) =>
    typeof token[key] !== "string" || !token[key] || token[key].length > 8192)) return null;
  const saved = Date.parse(token.savedAt);
  const url = new URL(token.baseUrl);
  if (!Number.isFinite(saved) || saved < startedAt || saved > now + 5000
    || url.protocol !== "https:" || url.hostname !== "ilinkai.weixin.qq.com"
    || url.username || url.password || url.port) throw new Error("token_identity_invalid");
  return token;
}

export function ownerMessage(message, ownerId) {
  return typeof ownerId === "string" && ownerId.length > 0 && message?.message_type === 1
    && !message.group_id && message.from_user_id === ownerId && !!message.context_token;
}

export function isAcpFailure(message) {
  return /^Failed to handle message: /.test(message)
    || /^\[[^\]\r\n]{1,256}\] (?:Agent prompt error|queue processing error|Failed to send session error): /.test(message);
}

export function atomicJson(file, value) {
  const temp = `${file}.tmp-${process.pid}`;
  const fd = fs.openSync(temp, "wx", 0o600);
  try {
    fs.writeFileSync(fd, JSON.stringify(value));
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  fs.renameSync(temp, file);
}

export async function runAdapter(manifestFile) {
  process.umask(0o077);
  const manifest = JSON.parse(fs.readFileSync(manifestFile, "utf8"));
  const directory = path.dirname(manifestFile);
  const startedAt = Date.now();
  const deadline = Math.min(startedAt + 300000, manifest.onboarding_deadline * 1000);
  const stateFile = path.join(directory, "state.json");
  const state = {
    protocol: 1, resource_id: manifest.resource_id, instance_id: manifest.instance_id,
    remote_operation_id: manifest.remote_operation_id, runtime_instance: manifest.runtime_instance,
    outcome: "awaiting_scan", login_status: "waiting", process_status: "running",
    qr_generation: 0, login_deadline: deadline / 1000,
  };
  let ownerId = null;
  let confirmationReported = false;
  let bridge;
  let ended = false;
  const tokenFile = path.join(directory, "storage", "token.json");
  const save = () => atomicJson(stateFile, { ...state, observed_at: Date.now() / 1000 });
  const clearQr = () => {
    if (state.qr_payload) state.qr_generation += 1;
    delete state.qr_payload;
    delete state.valid_until;
  };
  const confirm = () => {
    if (ownerId) return true;
    if (!confirmationReported) return false;
    const token = confirmedToken(tokenFile, startedAt);
    if (!token) return false;
    const savedAt = Date.parse(token.savedAt);
    if (savedAt > deadline) throw new Error("login_result_invalid");
    ownerId = token.userId;
    state.login_status = "confirmed";
    state.outcome = "login_confirmed";
    state.login_confirmed_at = savedAt / 1000;
    clearQr();
    save();
    return true;
  };
  const fail = (code, outcome = "failed") => {
    if (ended) return;
    ended = true;
    clearQr();
    state.outcome = outcome;
    if (!ownerId) state.login_status = outcome === "not_found" ? "unknown" : outcome;
    state.process_status = "exited";
    state.error_code = code;
    save();
    process.exitCode = 1;
    // Terminate only this supervised process tree; record removal never calls this path.
    process.exit(1);
  };
  const expire = (code) => {
    try {
      if (confirm()) return;
      if (!confirmationReported && !fs.lstatSync(tokenFile, { throwIfNoEntry: false })) {
        return fail(code, "expired");
      }
    } catch {
      return fail("login_result_invalid", "not_found");
    }
    fail("login_result_invalid", "not_found");
  };
  const finish = (code) => {
    if (ended) return;
    try {
      if (!confirm() && (confirmationReported || fs.lstatSync(tokenFile, { throwIfNoEntry: false }))) {
        return fail("login_result_invalid", "not_found");
      }
    } catch {
      return fail("login_result_invalid", "not_found");
    }
    fail(code);
  };
  const { WeChatAcpBridge, defaultConfig } = await import("wechat-acp");
  const config = defaultConfig({ instance: manifest.runtime_instance });
  config.storage = { dir: path.join(directory, "storage"), instance: manifest.runtime_instance,
    stateFile: path.join(directory, "storage", "state.json") };
  fs.mkdirSync(config.storage.dir, { mode: 0o700 });
  config.agent = {
    command: "/usr/bin/python3", args: [path.join(manifest.release_dir, "launcher.py"), manifestFile],
    cwd: manifest.work_dir, showThoughts: false, showDiffs: false,
    showImages: false, showAudio: false, showResources: false,
  };
  config.agents = {};
  config.session.maxConcurrentUsers = 1;
  class OwnerBridge extends WeChatAcpBridge {
    async handleMessage(message) {
      try {
        confirm();
        if (!ownerMessage(message, ownerId)) return;
        await super.handleMessage(message);
      } catch {
        if (!ownerId) fail("login_result_invalid", "not_found");
        else {
          state.error_code = "acp_message_failed";
          save();
        }
      }
    }
  }
  bridge = new OwnerBridge(config, (message) => {
    if (!ended && !ownerId && message === "Login successful!") {
      confirmationReported = true;
      clearQr();
      save();
    } else if (!ended && !ownerId && /^QR expired, refreshing \([1-3]\/3\)\.\.\.$/.test(message)) {
      clearQr();
      save();
    } else if (!ended && ownerId && isAcpFailure(message)) {
      state.error_code = "acp_message_failed";
      save();
    }
  });
  save();
  if (Date.now() >= deadline) return expire("login_timeout");
  bridge.start({
    forceLogin: true,
    renderQrUrl: (payload) => {
      const generatedAt = Date.now();
      if (ended || confirmationReported || generatedAt >= deadline) return;
      if (!validQr(payload)) return fail("qr_protocol_incompatible");
      state.qr_generation += 1;
      state.qr_payload = payload;
      state.valid_until = Math.min(generatedAt + QR_DISPLAY_MS, deadline) / 1000;
      save();
    },
  }).then(() => finish("bridge_exited"), (error) => {
    if (!ownerId && error?.message === "Login timeout (5 minutes)") expire("login_timeout");
    else if (!ownerId && error?.message === "QR code expired multiple times, please retry") expire("qr_refresh_exhausted");
    else finish("bridge_start_failed");
  });
  const timer = setInterval(() => {
    try {
      if (confirm()) {
        clearInterval(timer);
      } else if (Date.now() >= deadline) {
        expire("login_timeout");
      } else if (state.qr_payload && Date.now() >= state.valid_until * 1000) {
        clearQr();
        save();
      }
    } catch {
      fail("login_result_invalid", "not_found");
    }
  }, 100);
  for (const signal of ["SIGTERM", "SIGINT"]) process.once(signal, () => {
    if (ended) return;
    ended = true;
    clearInterval(timer);
    clearQr();
    state.process_status = "exited";
    state.outcome = ownerId ? "login_confirmed" : "failed";
    save();
    const timeout = setTimeout(() => process.exit(1), 5000);
    bridge.stop().then(() => { clearTimeout(timeout); process.exit(0); },
      () => { clearTimeout(timeout); process.exit(1); });
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  runAdapter(process.argv[2]).catch(() => process.exit(1));
}
