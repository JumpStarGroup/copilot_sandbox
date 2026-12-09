import React, { useEffect, useRef, useState } from "react";
import { Alert, Button, Checkbox, Input, Modal, QRCode, Space, Spin, Tag } from "antd";
import { CheckOutlined } from "@ant-design/icons";
import { useTranslation } from "react-i18next";

const bindingStages = new Set(["queued", "setup_dispatched", "setup_wait", "preflight", "start_dispatched", "awaiting_scan"]);
const activeStages = new Set([...bindingStages, "reconciling"]);
const progressSteps = ["prepare", "getQr", "scan", "done"];
const validName = (value) => value.length <= 100 && /^[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*$/.test(value);
export const defaultInstanceName = (name) => name.replace(/(^|[-_])sandbox_env(?=$|[-_])/i, "$1wechat_acp");
const retryKey = (id) => `wechat-retry:${id}`;

function remaining(until, now) {
  const seconds = Math.max(0, Math.ceil((Date.parse(until) - now) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function BindingProgress({ item, qr, now }) {
  const { t } = useTranslation();
  const done = item?.login_status === "confirmed";
  const waiting = item?.stage === "awaiting_scan";
  const currentQr = waiting && item.login_status === "waiting" && qr?.binding_id === item.id
    && qr.attempt_id === item.attempt_id && Date.parse(qr.valid_until) > now ? qr : null;
  const loginEnded = waiting && Date.parse(item.login_deadline) <= now;
  const step = done ? 3 : currentQr || loginEnded ? 2
    : waiting || item?.stage === "preflight" || item?.stage === "start_dispatched" ? 1 : 0;
  const hint = done ? "wechat.confirmed"
    : currentQr ? "wechat.scan"
    : loginEnded ? "wechat.qrExpired"
    : waiting && item.qr_generation > 0 ? "wechat.qrRefreshing"
    : `wechat.progress.${step === 0 ? "preparing" : "gettingQr"}`;

  return <section className="wechat-progress">
    <ol className="wechat-progress-steps" aria-label={t("wechat.progress.label")}>
      {progressSteps.map((name, index) => <li key={name} aria-current={index === step ? "step" : undefined}
        className={index < step || done ? "wechat-step-complete" : undefined}>
        <span aria-hidden="true">{index < step || done ? <CheckOutlined /> : index + 1}</span>
        {t(`wechat.progress.${name}`)}
      </li>)}
    </ol>
    <div className="wechat-progress-message" role="status">
      {!currentQr && !done && <Spin size="small" />}
      <div>
        <strong>{t(`wechat.progress.${progressSteps[step]}`)}</strong>
        <p>{t(hint)}</p>
      </div>
    </div>
    {currentQr && <div className="wechat-qr">
      <div role="img" aria-label={t("wechat.progress.qrLabel")}>
        <QRCode value={currentQr.qr_payload} size={224} bordered={false} />
      </div>
      <small>{t("wechat.qrDisplayRemaining", { time: remaining(currentQr.valid_until, now) })}</small>
    </div>}
    {!done && !loginEnded && <p className="wechat-progress-note">{t("wechat.progress.keepOpen")}</p>}
  </section>;
}

export default function WechatBindings({ resource, csrf, api, requestKeys, onClose }) {
  const { t, i18n } = useTranslation();
  const [data, setData] = useState(null);
  const [qr, setQr] = useState(null);
  const [error, setError] = useState(null);
  const [name, setName] = useState(() => defaultInstanceName(resource.environment_name));
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [bindingRequest, setBindingRequest] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const [revision, setRevision] = useState(0);
  const [now, setNow] = useState(Date.now());
  const heading = useRef(null);
  const controller = useRef(null);
  const submitLock = useRef(false);
  const seenQr = useRef(null);
  const base = `/api/v1/resources/${resource.id}`;
  const pending = requestKeys.get(resource.id);
  const activeBinding = data?.items.find((item) => bindingStages.has(item.stage) && item.login_status !== "confirmed");
  const confirmedBinding = data?.items.find((item) => item.login_status === "confirmed");
  const bindingInProgress = bindingRequest || (activeBinding && error !== "onboarding_overdue");
  const describeError = (code) => t(`wechat.errors.${code}`, { defaultValue: t("wechat.readFailed") });
  const date = (value) => value ? new Date(value).toLocaleString(i18n.language) : "—";

  useEffect(() => {
    const abort = new AbortController();
    controller.current = abort;
    let timer;
    async function read() {
      try {
        const unresolved = requestKeys.get(resource.id);
        if (unresolved) {
          try {
            const result = await api(`${base}/wechat-binding-requests/${unresolved.key}`, { signal: abort.signal });
            if (!["accepted", "removed"].includes(result.outcome)) throw new Error("Invalid request outcome");
            if (requestKeys.get(resource.id)?.key === unresolved.key) requestKeys.delete(resource.id);
          } catch (failure) {
            if (failure.status !== 404) throw failure;
          }
        }
        const result = await api(`${base}/wechat-bindings`, { signal: abort.signal });
        if (!Array.isArray(result.items) || typeof result.can_add !== "boolean"
          || result.items.some((item) => typeof item.id !== "string" || typeof item.stage !== "string"
            || !(item.attempt_id === null || typeof item.attempt_id === "string")
            || !Number.isInteger(item.qr_generation))) {
          throw new Error("Invalid binding response");
        }
        let retryUnresolved = false;
        for (const item of result.items) {
          const slot = retryKey(item.id);
          const pendingRetry = requestKeys.get(slot);
          if (!pendingRetry) continue;
          if (item.attempt_id !== pendingRetry.body.expected_attempt_id) requestKeys.delete(slot);
          else retryUnresolved = true;
        }
        let nextQr = null;
        const waiting = result.items.find((item) => item.attempt_id && item.login_status === "waiting");
        if (waiting) {
          const login = await api(`${base}/wechat-bindings/${waiting.id}/login`, { signal: abort.signal });
          if (abort.signal.aborted) return;
          const seen = seenQr.current?.attempt === waiting.attempt_id ? seenQr.current : null;
          if (login.attempt_id === waiting.attempt_id && Number.isInteger(login.qr_generation)
            && login.qr_generation >= waiting.qr_generation && login.qr_generation >= (seen?.generation ?? 0)) {
            const hasQr = login.login_status === "waiting" && typeof login.qr_payload === "string"
              && Date.parse(login.valid_until) > Date.now();
            const retired = !hasQr || (seen?.generation === login.qr_generation && seen.retired);
            seenQr.current = { attempt: waiting.attempt_id, generation: login.qr_generation, retired };
            waiting.login_deadline = login.login_deadline;
            if (!retired) nextQr = { ...login, binding_id: waiting.id };
          }
        }
        if (abort.signal.aborted) return;
        setNow(Date.now());
        setData(result);
        setQr(nextQr);
        setBindingRequest(false);
        const active = result.items.filter((item) => activeStages.has(item.stage));
        if (active.some((item) => !Number.isFinite(Date.parse(item.status_deadline))
          || Date.now() > Date.parse(item.status_deadline))) {
          setError("onboarding_overdue");
        } else {
          setError(requestKeys.has(resource.id) || retryUnresolved ? "request_outcome_unknown" : null);
          if (active.length) timer = setTimeout(read, 2000);
        }
      } catch (failure) {
        if (abort.signal.aborted) return;
        setQr(null);
        setData(null);
        setBindingRequest(false);
        setError(failure.code || "status_unavailable");
      }
    }
    read();
    const clock = setInterval(() => setNow(Date.now()), 1000);
    return () => { abort.abort(); clearTimeout(timer); clearInterval(clock); };
  }, [resource.id, revision, api, requestKeys]);

  const qrUntil = qr?.valid_until;
  useEffect(() => {
    if (!qrUntil) return;
    const timer = setTimeout(() => setNow(Date.now()), Math.max(0, Date.parse(qrUntil) - Date.now()));
    return () => clearTimeout(timer);
  }, [qrUntil]);

  async function mutate(path, method, body, headers = {}) {
    return api(path, {
      method, signal: controller.current.signal,
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, ...headers },
      body: JSON.stringify(body),
    });
  }

  async function create() {
    if (submitLock.current || !data?.can_add || !confirmed || !validName(name)) return;
    submitLock.current = true;
    heading.current?.focus();
    setBusy(true);
    setBindingRequest(true);
    setError(null);
    setQr(null);
    const request = pending || { key: crypto.randomUUID(), body: {
      instance_name: name, risk_acknowledged: true, risk_notice_version: "wechat-v1",
    } };
    requestKeys.set(resource.id, request);
    const signal = controller.current.signal;
    try {
      const result = await mutate(`${base}/wechat-bindings`, "POST", request.body, { "Idempotency-Key": request.key });
      if (!result.instance_id || !["accepted", "removed"].includes(result.outcome)) throw new Error("Invalid create result");
      if (requestKeys.get(resource.id)?.key === request.key) requestKeys.delete(resource.id);
      if (!signal.aborted) {
        setData(null);
        setRevision((value) => value + 1);
      }
    } catch (failure) {
      if (failure.status && failure.status < 500 && requestKeys.get(resource.id)?.key === request.key) {
        requestKeys.delete(resource.id);
      }
      if (!signal.aborted) {
        setBindingRequest(false);
        setError(failure.status && failure.status < 500 ? failure.code : "request_outcome_unknown");
      }
    } finally {
      submitLock.current = false;
      if (!signal.aborted) setBusy(false);
    }
  }

  async function reconcile(item) {
    if (submitLock.current) return;
    submitLock.current = true;
    setBusy(true);
    setQr(null);
    const signal = controller.current.signal;
    try {
      await mutate(`${base}/wechat-bindings/${item.id}/reconcile`, "POST", {});
      if (!signal.aborted) setRevision((value) => value + 1);
    } catch (failure) {
      if (!signal.aborted) setError(failure.code || "request_outcome_unknown");
    } finally {
      submitLock.current = false;
      if (!signal.aborted) setBusy(false);
    }
  }

  async function retryLogin(item) {
    if (submitLock.current || !item.can_retry_login) return;
    submitLock.current = true;
    heading.current?.focus();
    setBusy(true);
    setBindingRequest(true);
    setQr(null);
    setError(null);
    const slot = retryKey(item.id);
    const request = requestKeys.get(slot) || {
      key: crypto.randomUUID(), body: { expected_attempt_id: item.attempt_id },
    };
    requestKeys.set(slot, request);
    const signal = controller.current.signal;
    try {
      const result = await mutate(`${base}/wechat-bindings/${item.id}/login-retries`, "POST",
        request.body, { "Idempotency-Key": request.key });
      if (typeof result.attempt_id !== "string" || result.attempt_id === item.attempt_id) {
        throw new Error("Invalid retry result");
      }
      requestKeys.delete(slot);
      if (!signal.aborted) {
        setData(null);
        setRevision((value) => value + 1);
      }
    } catch (failure) {
      if (failure.status && failure.status < 500) requestKeys.delete(slot);
      if (!signal.aborted) {
        setBindingRequest(false);
        setError(failure.code || "request_outcome_unknown");
        if (failure.status === 409) {
          setData(null);
          setRevision((value) => value + 1);
        }
      }
    } finally {
      submitLock.current = false;
      if (!signal.aborted) setBusy(false);
    }
  }

  function remove(item) {
    Modal.confirm({
      title: t("wechat.remove"), content: t("wechat.removeWarning"),
      okText: t("confirm"), cancelText: t("cancel"), okButtonProps: { danger: true },
      onOk: async () => {
        const signal = controller.current.signal;
        try {
          const result = await mutate(`${base}/wechat-bindings/${item.id}`, "DELETE",
            { confirm_record_only: true, risk_notice_version: "wechat-remove-v1" });
          if (result.outcome !== "record_removed" || result.bridge_revoked !== false) throw new Error("Invalid removal result");
          requestKeys.delete(retryKey(item.id));
          if (!signal.aborted) { setQr(null); setRevision((value) => value + 1); }
        } catch (failure) {
          if (!signal.aborted) { setQr(null); setError(failure.code || "request_outcome_unknown"); }
          throw failure;
        }
      },
    });
  }

  function requestClose() {
    if (confirmClose) return;
    if (bindingInProgress) setConfirmClose(true);
    else onClose();
  }

  return <><Modal open title={t("wechat.title")} onCancel={requestClose} footer={null} width={680}
    keyboard={!confirmClose} destroyOnClose>
    <div className="wechat-panel">
      <div className="activation-heading" ref={heading} tabIndex={-1}>
        <span className="activation-index">WECHAT / COPILOT ACP</span>
        <strong>{resource.environment_name}</strong>
      </div>
      {(bindingInProgress || confirmedBinding) && <BindingProgress item={confirmedBinding || activeBinding} qr={qr} now={now} />}
      <Alert type="info" showIcon message={t("wechat.scope")} description={t("wechat.background")} />
      {!bindingInProgress && <p className="activation-note">{t("wechat.closeNote")}</p>}
      {error && <Alert type="error" showIcon message={describeError(error)} description={
        <Button size="small" disabled={busy} onClick={() => setRevision((value) => value + 1)}>{t("readStatusAgain")}</Button>
      } />}
      {!data && !error && !bindingInProgress && <Spin />}
      {data && <>
        {data.items.map((item) => <section key={item.id} className="wechat-instance">
          <strong>{item.instance_name}</strong>
          <code>{item.runtime_instance}</code>
          <Space wrap>
            <Tag color={item.login_status === "confirmed" ? "green" : "default"}>
              {t(`wechat.login.${item.login_status}`, { defaultValue: t("wechat.login.unknown") })}
            </Tag>
            <span>{t(`wechat.stages.${item.stage}`, { defaultValue: t("wechat.login.unknown") })}</span>
          </Space>
          <small>{t("wechat.process")}: {t(`wechat.processStates.${item.process_status}`, { defaultValue: t("wechat.login.unknown") })}
            {" · "}{t("wechat.observed")}: {date(item.last_observed_at)}</small>
          <small>{t("wechat.created")}: {date(item.created_at)}{" · "}{t("wechat.confirmedAt")}: {date(item.login_confirmed_at)}</small>
          {item.last_error_code && <Alert type="error" showIcon message={describeError(item.last_error_code)}
            description={<code>{item.last_error_code}</code>} />}
          {item.attempt_id === null && <small>{t("wechat.errors.wechat_legacy_unverifiable")}</small>}
          {item.attempt_id && item.can_reconcile === false && <small>{t("wechat.errors.wechat_release_unavailable")}</small>}
          <Space wrap>
            {item.can_retry_login && <Button type="primary" disabled={busy} onClick={() => retryLogin(item)}>
              {t(requestKeys.has(retryKey(item.id)) ? "wechat.retrySame" : "wechat.retryLogin")}
            </Button>}
            <Button disabled={busy || !item.can_reconcile || activeStages.has(item.stage)}
              onClick={() => reconcile(item)}>{t("wechat.reconcile")}</Button>
            <Button danger disabled={busy} onClick={() => remove(item)}>{t("wechat.remove")}</Button>
          </Space>
        </section>)}
        {!data.items.length && <div className="wechat-create">
          <p>{t("wechat.empty")}</p>
          {data.add_block_reason && <Alert type="warning" showIcon message={describeError(data.add_block_reason)} />}
          <label htmlFor="wechat-instance-name">{t("wechat.name")}</label>
          <Input id="wechat-instance-name" value={pending?.body.instance_name ?? name}
            onChange={(event) => setName(event.target.value)} disabled={busy || !!pending || !data.can_add}
            status={!validName(name) ? "error" : undefined} autoComplete="off" />
          <small>{t("wechat.nameRule")}</small>
          <Alert type="warning" showIcon message={t("wechat.riskTitle")} description={t("wechat.risk")} />
          <Checkbox checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)}>{t("wechat.acknowledge")}</Checkbox>
          <Button type="primary" loading={busy} disabled={!data.can_add || !confirmed || !validName(name)}
            onClick={create}>{t(pending ? "wechat.retrySame" : "wechat.add")}</Button>
        </div>}
        <Alert type="warning" showIcon message={t("wechat.persistentWarning")} />
      </>}
    </div>
  </Modal>
    <Modal open={confirmClose} title={t("wechat.progress.closeTitle")} onCancel={() => setConfirmClose(false)}
      maskClosable={false} footer={[
        <Button key="close" onClick={onClose}>{t("wechat.progress.closeForNow")}</Button>,
        <Button key="wait" type="primary" onClick={() => setConfirmClose(false)}>{t("wechat.progress.keepWaiting")}</Button>,
      ]}>
      <p>{t("wechat.progress.closeDescription")}</p>
    </Modal>
  </>;
}
