import React, { useEffect, useState } from "react";
import { Alert, Button, Input, Radio, Space, Spin, Switch, Table } from "antd";
import { useTranslation } from "react-i18next";

const SIZE = 20;
const RULES_URL = "/api/v1/admin/keepalive/rules";
const DNS_LABEL = /^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$/;
const TIME_ZONE_KEY = "keepalive.timeZone";
const ISO_TIME = /^((?:\d{4}|\+\d{6})-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})?$/;

function isStorageError(error) {
  return error instanceof DOMException && ["SecurityError", "QuotaExceededError"].includes(error.name);
}

function readTimePreference() {
  try {
    const saved = window.localStorage.getItem(TIME_ZONE_KEY);
    const storageWarning = saved !== null && !["utc", "browser"].includes(saved);
    return { mode: saved === "utc" ? "utc" : "browser", storageWarning };
  } catch (error) {
    if (!isStorageError(error)) throw error;
    return { mode: "browser", storageWarning: true };
  }
}

function parseTime(value, fromApi = false) {
  const [, clock, fraction = "", offset] = ISO_TIME.exec(value) ?? [];
  // The API can return naive database timestamps; only those may omit the UTC offset.
  if (!clock || (!fromApi && (!offset || fraction.length > 3))) return null;
  const wall = `${clock}.${fraction.slice(0, 3).padEnd(3, "0")}`;
  const calendar = new Date(`${wall}Z`);
  if (!Number.isFinite(calendar.getTime()) || calendar.toISOString() !== `${wall}Z`) return null;
  const instant = new Date(`${wall}${offset ?? "Z"}`);
  const year = instant.getUTCFullYear();
  return year >= 1 && year <= 9999 ? instant.toISOString() : null;
}

function formatTime(utc, mode) {
  if (!utc || mode === "utc") return utc;
  const instant = new Date(utc);
  const minutes = -instant.getTimezoneOffset();
  const absolute = Math.abs(minutes);
  const hours = String(Math.floor(absolute / 60)).padStart(2, "0");
  const remainder = String(absolute % 60).padStart(2, "0");
  const wall = new Date(instant.getTime() + minutes * 60_000).toISOString().slice(0, -1);
  return `${wall}${minutes < 0 ? "-" : "+"}${hours}:${remainder}`;
}

function reformatBound(value, mode) {
  const utc = parseTime(value.trim());
  return utc === null ? value : formatTime(utc, mode);
}

function validateRuleSnapshot(value) {
  if (!Number.isSafeInteger(value?.version) || value.version < 1 || typeof value.updated_at !== "string" ||
      !Array.isArray(value.rules) ||
      value.rules.some((rule) => typeof rule?.host !== "string" || typeof rule.enabled !== "boolean")) {
    throw new Error("Invalid keepalive rule response.");
  }
  return value;
}

function KeepaliveRules({ request, csrf, onAccessLost }) {
  const { t } = useTranslation();
  const [current, setCurrent] = useState(null);
  const [draft, setDraft] = useState(null);
  const [hostInput, setHostInput] = useState("");
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(null);

  async function load(signal = AbortSignal.timeout(15000)) {
    const snapshot = await request(RULES_URL, { cache: "no-store", signal });
    setCurrent(validateRuleSnapshot(snapshot));
  }

  function report(err, message) {
    if ([401, 403].includes(err.status)) onAccessLost(err);
    else setError(message);
  }

  useEffect(() => {
    const controller = new AbortController();
    load(AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]))
      .catch((err) => {
        if (!controller.signal.aborted) report(err, t("keepalive.rulesLoadFailed"));
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false);
      });
    return () => controller.abort();
  }, []);

  const rules = draft?.rules ?? current?.rules ?? [];
  const stale = draft && current && draft.version !== current.version;

  function edit(next) {
    setDraft({ version: draft?.version ?? current.version, rules: next });
  }

  function add() {
    const raw = hostInput.trim();
    const host = raw.toLowerCase();
    const labels = raw.split(".");
    if (raw.length > 253 || labels.length < 2 || /^\d+$/.test(labels.at(-1)) ||
        !labels.every((label) => DNS_LABEL.test(label))) {
      setError(t("keepalive.invalidDomain"));
    } else if (rules.some((rule) => rule.host === host)) {
      setError(t("keepalive.duplicateDomain"));
    } else if (rules.length >= 50) {
      setError(t("keepalive.domainLimit"));
    } else {
      edit([...rules, { host, enabled: true }]);
      setHostInput("");
      setError(null);
    }
  }

  function move(index, delta) {
    const next = [...rules];
    [next[index], next[index + delta]] = [next[index + delta], next[index]];
    edit(next);
  }

  async function reload() {
    setBusy(true);
    setError(null);
    try {
      await load();
    } catch (err) {
      report(err, t("keepalive.rulesLoadFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const snapshot = await request(RULES_URL, {
        method: "PUT",
        signal: AbortSignal.timeout(15000),
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ expected_version: draft.version, rules: draft.rules }),
      });
      setCurrent(validateRuleSnapshot(snapshot));
      setDraft(null);
    } catch (err) {
      if (err.status === 400) setError(err.message);
      else if ([401, 403].includes(err.status)) onAccessLost(err);
      else {
        setCurrent(null);
        setError(t(err.status === 409 ? "keepalive.rulesConflict" : "keepalive.rulesSaveUnknown"));
        try {
          await load();
        } catch (readError) {
          report(readError, t("keepalive.rulesReloadFailed"));
        }
      }
    } finally {
      setBusy(false);
    }
  }

  const readOnly = busy || !current || !!stale;
  return <>
    <h3>{t("keepalive.rulesTitle")}</h3>
    <p>{t("keepalive.rulesNotice")}</p>
    {error && <Alert type="warning" showIcon message={error} />}
    {stale && <Alert type="warning" showIcon message={t("keepalive.rulesStale")} description={
      <ol>{current.rules.map((rule) => <li key={rule.host}>
        <code>{rule.host}</code> — {t(rule.enabled ? "keepalive.enabled" : "keepalive.disabled")}
      </li>)}</ol>
    } />}
    {busy && !current && !draft && <Spin />}
    {!current && !busy && <Button onClick={reload}>{t("keepalive.retry")}</Button>}
    {(current || draft) && <>
      <ol>{rules.map((rule, index) => <li key={rule.host}>
        <Space wrap>
          <code>{rule.host}</code>
          <Switch checked={rule.enabled} disabled={readOnly}
            aria-label={`${t("keepalive.ruleEnabled")} ${rule.host}`}
            checkedChildren={t("keepalive.enabled")} unCheckedChildren={t("keepalive.disabled")}
            onChange={(enabled) => edit(rules.map((item) => item.host === rule.host ? { ...item, enabled } : item))} />
          <Button disabled={readOnly || index === 0} aria-label={`${t("keepalive.moveUp")} ${rule.host}`}
            onClick={() => move(index, -1)}>{t("keepalive.moveUp")}</Button>
          <Button disabled={readOnly || index === rules.length - 1} aria-label={`${t("keepalive.moveDown")} ${rule.host}`}
            onClick={() => move(index, 1)}>{t("keepalive.moveDown")}</Button>
        </Space>
      </li>)}</ol>
      <Space wrap>
        <Input value={hostInput} disabled={readOnly} aria-label={t("keepalive.domain")}
          placeholder="example.com" onChange={(event) => setHostInput(event.target.value)} onPressEnter={add} />
        <Button onClick={add} disabled={readOnly || !hostInput.trim()}>{t("keepalive.addDomain")}</Button>
        <Button type="primary" onClick={save} loading={busy} disabled={readOnly || !draft}>{t("keepalive.save")}</Button>
        <Button disabled={busy || !current || (!draft && !hostInput)} onClick={() => {
          setDraft(null); setHostInput(""); setError(null);
        }}>{t("keepalive.resetRules")}</Button>
      </Space>
    </>}
  </>;
}

export default function KeepaliveAdmin({ request, csrf, onAccessLost }) {
  const { t } = useTranslation();
  const [plans, setPlans] = useState(null);
  const [history, setHistory] = useState(null);
  const [error, setError] = useState(null);
  const [planOffset, setPlanOffset] = useState(0);
  const [offset, setOffset] = useState(0);
  const [resourceId, setResourceId] = useState("");
  const [{ mode, storageWarning }, setTimePreference] = useState(readTimePreference);
  const [query, setQuery] = useState(() => ({
    resourceId: "", from: new Date(Date.now() - 7 * 86400000).toISOString(), to: "",
  }));
  const [from, setFrom] = useState(() => formatTime(query.from, mode));
  const [to, setTo] = useState("");
  const [revision, setRevision] = useState(0);
  const [editing, setEditing] = useState({});
  const [saving, setSaving] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    setPlans(null);
    request(`/api/v1/admin/keepalive/sandboxes?limit=${SIZE}&offset=${planOffset}`, {
      listMeta: true, cache: "no-store", signal: controller.signal,
    }).then(setPlans).catch((err) => {
      if (controller.signal.aborted) return;
      if ([401, 403].includes(err.status)) onAccessLost(err);
      else { setPlans({ error: true }); setError(err.message); }
    });
    return () => controller.abort();
  }, [planOffset, revision]);

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ limit: String(SIZE), offset: String(offset) });
    if (query.resourceId) params.set("resource_id", query.resourceId);
    if (query.from) params.set("from", query.from);
    if (query.to) params.set("to", query.to);
    setHistory(null);
    request(`/api/v1/admin/keepalive/attempts?${params}`, {
      listMeta: true, cache: "no-store", signal: controller.signal,
    }).then(setHistory).catch((err) => {
      if (controller.signal.aborted) return;
      if ([401, 403].includes(err.status)) onAccessLost(err);
      else { setHistory({ error: true }); setError(err.message); }
    });
    return () => controller.abort();
  }, [query, offset, revision]);

  async function save(item) {
    const value = editing[item.id] ?? String(item.interval_seconds);
    if (!/^\d+$/.test(value) || Number(value) < 150 || Number(value) > 600) {
      setError(t("keepalive.invalidInterval"));
      return;
    }
    setSaving(item.id);
    setError(null);
    try {
      await request(`/api/v1/admin/keepalive/sandboxes/${encodeURIComponent(item.id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ interval_seconds: Number(value), expected_generation: item.generation }),
      });
      setEditing((current) => { const next = { ...current }; delete next[item.id]; return next; });
    } catch (err) {
      if ([401, 403].includes(err.status)) onAccessLost(err);
      else if (err.status === 409) {
        setEditing((current) => { const next = { ...current }; delete next[item.id]; return next; });
        setError(t("keepalive.conflict"));
      } else setError(err.message);
    } finally {
      setSaving(null);
      setRevision((n) => n + 1);
    }
  }

  function changeTimeZone(event) {
    const nextMode = event.target.value;
    let warning = false;
    try {
      window.localStorage.setItem(TIME_ZONE_KEY, nextMode);
    } catch (error) {
      if (!isStorageError(error)) throw error;
      warning = true;
    }
    setTimePreference({ mode: nextMode, storageWarning: warning });
    setFrom((value) => reformatBound(value, nextMode));
    setTo((value) => reformatBound(value, nextMode));
  }

  function searchHistory() {
    const start = from ? parseTime(from.trim()) : "";
    const end = to ? parseTime(to.trim()) : "";
    if (start === null || end === null || (start && end && start > end)) {
      setError(t("keepalive.invalidRange"));
      return;
    }
    setFrom(formatTime(start, mode));
    setTo(formatTime(end, mode));
    setError(null);
    setOffset(0);
    setQuery({ resourceId: resourceId.trim(), from: start, to: end });
  }

  const zone = mode === "utc" ? "UTC" : Intl.DateTimeFormat().resolvedOptions().timeZone;
  function renderTime(value) {
    if (value === null) return "—";
    const utc = parseTime(value, true);
    if (!utc) return t("keepalive.invalidTimestamp");
    const label = formatTime(utc, mode).replace("T", " ").replace(/\.\d{3}/, " UTC").replace(/Z$/, "");
    return <time dateTime={utc}>{label}</time>;
  }

  const planColumns = [
    { title: t("keepalive.sandbox"), dataIndex: "azure_sandbox_id", key: "id",
      render: (value, item) => <><code>{value}</code><br />{item.environment_name}</> },
    { title: t("keepalive.interval"), key: "interval", render: (_, item) => item.status !== "active"
      ? t(`keepalive.status.${item.status}`, { defaultValue: item.status })
      : <Space><Input aria-label={`${t("keepalive.interval")} ${item.environment_name}`}
          value={editing[item.id] ?? String(item.interval_seconds)} onChange={(e) =>
            setEditing((current) => ({ ...current, [item.id]: e.target.value }))} style={{ width: 85 }} />
        <Button loading={saving === item.id} disabled={!!saving} onClick={() => save(item)}>{t("keepalive.save")}</Button></Space> },
    { title: t("keepalive.next", { zone }), dataIndex: "next_check_at", key: "next", render: renderTime },
    { title: t("keepalive.last"), dataIndex: "last_outcome", key: "last",
      render: (value) => value ? t(`keepalive.status.${value}`, { defaultValue: value }) : "—" },
  ];
  const historyColumns = [
    { title: t("keepalive.time", { zone }), dataIndex: "recorded_at", key: "time", render: renderTime },
    { title: t("keepalive.sandbox"), dataIndex: "sandbox_id", key: "sandbox",
      render: (value) => <code>{value}</code> },
    { title: t("keepalive.interval"), dataIndex: "interval_seconds", key: "interval" },
    { title: t("keepalive.evidence"), key: "evidence", render: (_, item) => <>
      {item.matched_host && <><code>{item.matched_host}</code> · {item.decision_type}<br /></>}
      {item.rule_version === null ? t("keepalive.legacyRules") :
        t("keepalive.ruleVersion", { version: item.rule_version })}
    </> },
    { title: t("keepalive.outcome"), dataIndex: "status", key: "status",
      render: (value) => t(`keepalive.status.${value}`, { defaultValue: value }) },
  ];
  return <section>
    <p>{t("keepalive.notice")}</p>
    <Space wrap>
      <span>{t("keepalive.timeZone")}</span>
      <Radio.Group aria-label={t("keepalive.timeZone")} value={mode} onChange={changeTimeZone}
        optionType="button" options={[
          { label: t("keepalive.browserTimeZone"), value: "browser" },
          { label: "UTC", value: "utc" },
        ]} />
    </Space>
    {storageWarning && <Alert type="warning" showIcon message={t("keepalive.timePreferenceUnavailable")} />}
    {error && <Alert type="error" showIcon message={t("keepalive.error")} description={error}
      action={<Button onClick={() => { setError(null); setRevision((n) => n + 1); }}>{t("keepalive.retry")}</Button>} />}
    <KeepaliveRules request={request} csrf={csrf} onAccessLost={onAccessLost} />
    <h3>{t("keepalive.config")}</h3>
    {plans === null ? <Spin /> : plans.error ? null : <>
      <Table rowKey="id" columns={planColumns} dataSource={plans.rows} pagination={false}
        locale={{ emptyText: t("keepalive.noCandidates") }} scroll={{ x: true }} />
      <Button onClick={() => { setError(null); setRevision((n) => n + 1); }}>{t("keepalive.refresh")}</Button>
      <Space><Button disabled={!planOffset} onClick={() => setPlanOffset(Math.max(0, planOffset - SIZE))}>{t("keepalive.previous")}</Button>
        <span>{plans.total}</span>
        <Button disabled={planOffset + SIZE >= plans.total} onClick={() => setPlanOffset(planOffset + SIZE)}>{t("keepalive.nextPage")}</Button></Space>
    </>}
    <h3>{t("keepalive.history")}</h3>
    <Space wrap align="end">
      <label>{t("keepalive.filterSandbox")}
        <Input value={resourceId} onChange={(e) => setResourceId(e.target.value)} />
      </label>
      <label>{t("keepalive.from", { zone })}
        <Input value={from} style={{ minWidth: 255 }} onChange={(e) => setFrom(e.target.value)} />
      </label>
      <label>{t("keepalive.to", { zone })}
        <Input value={to} style={{ minWidth: 255 }} onChange={(e) => setTo(e.target.value)} />
      </label>
      <Button onClick={searchHistory}>{t("keepalive.search")}</Button>
    </Space>
    <p>{t("keepalive.timeFilterHint")}</p>
    {history === null ? <Spin /> : history.error ? null : <>
      <Table rowKey="id" columns={historyColumns} dataSource={history.rows} pagination={false}
        locale={{ emptyText: t("keepalive.empty") }} scroll={{ x: true }} />
      <Space><Button disabled={!offset} onClick={() => setOffset(Math.max(0, offset - SIZE))}>{t("keepalive.previous")}</Button>
        <span>{history.total}</span>
        <Button disabled={offset + SIZE >= history.total} onClick={() => setOffset(offset + SIZE)}>{t("keepalive.nextPage")}</Button></Space>
    </>}
  </section>;
}
