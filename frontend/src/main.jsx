import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Alert, Button, Checkbox, ConfigProvider, Form, Input, Modal, Popconfirm,
  Space, Spin, Table, Tag, message,
} from "antd";
import { ArrowRightOutlined, GithubOutlined, GlobalOutlined, LogoutOutlined } from "@ant-design/icons";
import { useTranslation } from "react-i18next";
import "./i18n";
import "./style.css";

const PAGE_SIZE = 20;
const endpoints = {
  requests: "/api/v1/requests",
  resources: "/api/v1/resources",
  admin: "/api/v1/admin/requests",
  adminResources: "/api/v1/admin/resources",
  audit: "/api/v1/admin/audit-events",
};

async function api(path, options = {}) {
  const response = await fetch(path, { credentials: "same-origin", ...options });
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new Error(`Invalid API response (HTTP ${response.status})`);
  }
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(body.message || body.error || `HTTP ${response.status}`);
    error.code = body.error;
    throw error;
  }
  return body;
}

function App() {
  const { t, i18n } = useTranslation();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState("requests");
  const [offset, setOffset] = useState(0);
  const [rows, setRows] = useState([]);
  const [listLoading, setListLoading] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [selected, setSelected] = useState(null);
  const [reconciliation, setReconciliation] = useState(null);
  const [activation, setActivation] = useState(null);
  const [activationStatus, setActivationStatus] = useState(null);
  const [activationError, setActivationError] = useState(null);
  const [activationConfirmed, setActivationConfirmed] = useState(false);
  const [pat, setPat] = useState("");
  const [activationVersion, setActivationVersion] = useState(0);
  const [decision, setDecision] = useState("approve");
  const [busy, setBusy] = useState(false);
  const [form] = Form.useForm();
  const [reviewForm] = Form.useForm();
  const [reconciliationForm] = Form.useForm();

  const showError = (prefix, error) => {
    const detail = error.code ? t(`errors.${error.code}`, { defaultValue: error.message }) : error.message;
    message.error(`${t(prefix)}: ${detail}`);
  };

  const resourceError = (code, fallback) => {
    const httpStatus = /^azure_create_http_(4\d\d)(?:_(quota|credential|disk_image|resources|lifecycle|preset|labels|preset_source_conflict|preset_source_required|preset_credential_required|preset_unsupported|preset_invalid|preset_required))?$/.exec(code || "");
    return httpStatus
      ? `${t("resourceErrors.azure_create_http", { status: httpStatus[1] })}${httpStatus[2] ? ` ${t(`azureDiagnostic.${httpStatus[2]}`)}` : ""}`
      : t(`resourceErrors.${code}`, { defaultValue: fallback });
  };

  useEffect(() => {
    document.documentElement.lang = i18n.language;
  }, [i18n.language]);

  useEffect(() => {
    api("/api/v1/me").then(setUser).catch((error) => {
      if (error.code !== "authentication_required") showError("loadError", error);
    }).finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!user) return undefined;
    let active = true;
    async function load() {
      try {
        const data = await api(`${endpoints[page]}?limit=${PAGE_SIZE}&offset=${offset}`);
        if (active) setRows(data);
      } catch (error) {
        if (active) showError("loadError", error);
      } finally {
        if (active) setListLoading(false);
      }
    }
    setListLoading(true);
    load();
    const timer = setInterval(load, 15000);
    return () => { active = false; clearInterval(timer); };
  }, [user, page, offset, refreshKey]);

  useEffect(() => {
    if (!activation) return undefined;
    let active = true;
    let timer;
    let wasRunning = false;
    async function loadActivation() {
      try {
        const status = await api(`/api/v1/resources/${activation.id}/activation`, { cache: "no-store" });
        if (!active) return;
        setActivationStatus(status);
        setActivationError(null);
        if (status.operation_type === "activate") {
          wasRunning = true;
          timer = setTimeout(loadActivation, 2000);
        } else if (wasRunning) {
          setRefreshKey((value) => value + 1);
        }
      } catch (error) {
        if (active) setActivationError(error);
      }
    }
    loadActivation();
    return () => { active = false; clearTimeout(timer); };
  }, [activation?.id, activationVersion]);

  function closeActivation() {
    setActivation(null);
    setActivationStatus(null);
    setActivationError(null);
    setActivationConfirmed(false);
    setPat("");
  }

  function openActivation(item) {
    setActivationStatus(null);
    setActivationError(null);
    setActivationConfirmed(false);
    setPat("");
    setActivation(item);
  }

  async function changeActivation(action = "") {
    setBusy(true);
    setActivationError(null);
    try {
      await api(`/api/v1/resources/${activation.id}/activation${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": user.csrf },
        body: JSON.stringify(action ? {} : {
          confirmed: true,
          ...(user?.pat_activation_available && !activationStatus?.pat_credential_reusable ? { pat } : {}),
        }),
      });
      setPat("");
      if (action) setActivationStatus((current) => current && { ...current, user_code: undefined });
      setActivationVersion((value) => value + 1);
      setRefreshKey((value) => value + 1);
    } catch (error) {
      setPat("");
      setActivationError(error);
      if (["credential_outcome_unknown", "pat_credential_failed"].includes(error.code)) {
        setActivationVersion((value) => value + 1);
        setRefreshKey((value) => value + 1);
      }
    } finally {
      setBusy(false);
    }
  }

  function navigate(nextPage) {
    setRows([]);
    setOffset(0);
    setPage(nextPage);
  }

  async function mutate(path, body = {}, method = "POST") {
    setBusy(true);
    try {
      await api(path, {
        method,
        headers: { "Content-Type": "application/json", "X-CSRF-Token": user.csrf },
        body: JSON.stringify(body),
      });
      setRefreshKey((value) => value + 1);
      message.success(t("actionAccepted"));
      return true;
    } catch (error) {
      showError("actionError", error);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    try {
      await api("/api/auth/logout", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": user.csrf },
        body: "{}",
      });
      setUser(null);
      closeActivation();
      navigate("requests");
    } catch (error) {
      showError("actionError", error);
    } finally {
      setBusy(false);
    }
  }

  async function submitReview(values) {
    if (await mutate(`/api/v1/admin/requests/${selected.id}/decision`, {
      decision, reason: values.reason || "", environment_name: values.environment_name || null,
    })) {
      setSelected(null);
      reviewForm.resetFields();
    }
  }

  async function openReview(item) {
    reviewForm.resetFields();
    setDecision("approve");
    setSelected(item);
    setBusy(true);
    try {
      const suggestion = await api(`/api/v1/admin/requests/${item.id}/environment-name-suggestion`);
      reviewForm.setFieldsValue({ environment_name: suggestion.environment_name });
    } catch (error) {
      showError("loadError", error);
    } finally {
      setBusy(false);
    }
  }

  async function submitReconciliation(values) {
    if (await mutate(`/api/v1/admin/resources/${reconciliation.id}/reconcile-create`, values)) {
      setReconciliation(null);
      reconciliationForm.resetFields();
    }
  }

  function confirmReady(item) {
    Modal.confirm({
      title: t("confirmReady"),
      content: t("confirmReadyDescription", { name: item.environment_name }),
      okText: t("confirm"),
      cancelText: t("cancel"),
      onOk: () => mutate(`/api/v1/resources/${item.id}/readiness-confirmation`, {
        confirmed: true, reason: t("readinessAuditReason"),
      }),
    });
  }

  function confirmDelete(item) {
    Modal.confirm({
      title: t("deleteResource"),
      content: t("deleteWarning", { name: item.environment_name }),
      okText: t("deleteResource"),
      okButtonProps: { danger: true },
      cancelText: t("cancel"),
      onOk: () => mutate(`/api/v1/admin/resources/${item.id}`, { confirmed: true }, "DELETE"),
    });
  }

  const statusTag = (value) => {
    if (!value) return "—";
    const colors = {
      approved: "green", completed: "green", running: "green", ready: "green",
      failed: "red", rejected: "red", not_ready: "red", needs_reconciliation: "red",
      pending: "gold", queued: "gold", manual_verification_required: "gold",
      awaiting_activation: "gold", awaiting_reauthorization: "gold", stopped: "default", deleted: "default",
    };
    return <Tag color={colors[value] || "blue"}>{t(`states.${value}`, { defaultValue: value })}</Tag>;
  };

  const requestColumns = [
    ...(page === "admin" ? [{ title: t("owner"), dataIndex: "owner", key: "owner" }] : []),
    { title: t("purpose"), dataIndex: "purpose", key: "purpose" },
    { title: t("status"), dataIndex: "status", key: "status", render: statusTag },
    { title: t("environment"), dataIndex: "environment_name", key: "environment", render: (value) => value || "—" },
    { title: t("delivery"), dataIndex: "delivery_status", key: "delivery", render: statusTag },
    { title: t("reason"), key: "reason", render: (_, item) => item.decision_reason || item.delivery_message || "—" },
    {
      title: t("actions"), key: "actions", render: (_, item) => {
        if (page === "requests" && item.status === "approved" && item.resource_id &&
            ["awaiting_activation", "queued", "creating", "initializing", "failed", "awaiting_reauthorization"].includes(item.delivery_status)) {
          return <Button disabled={busy} onClick={() => openActivation({
            id: item.resource_id, environment_name: item.environment_name,
          })}>{t(item.delivery_status === "awaiting_activation" ? "activate" : "activationProgress")}</Button>;
        }
        if (item.status !== "pending") return "—";
        if (page === "admin") {
          return <Button disabled={busy} onClick={() => openReview(item)}>{t("review")}</Button>;
        }
        return <Popconfirm title={t("withdrawConfirm")} okText={t("confirm")} cancelText={t("cancel")}
          onConfirm={() => mutate(`/api/v1/requests/${item.id}/withdraw`)}>
          <Button disabled={busy}>{t("withdraw")}</Button>
        </Popconfirm>;
      },
    },
  ];

  const resourceColumns = [
    ...(page === "adminResources" ? [{ title: t("owner"), dataIndex: "owner", key: "owner" }] : []),
    { title: t("environment"), dataIndex: "environment_name", key: "environment" },
    { title: t("delivery"), dataIndex: "provisioning_status", key: "delivery", render: statusTag },
    { title: t("lifecycle"), key: "lifecycle", render: (_, item) => <>{statusTag(item.lifecycle_status)}
      {item.operation_stage === "refresh_failed" && <Tag color="red">{t("refreshFailedShort")}</Tag>}</> },
    { title: t("readiness"), dataIndex: "readiness_status", key: "readiness", render: statusTag },
    { title: t("operation"), dataIndex: "operation_type", key: "operation", render: (value) => value ? t(`operations.${value}`, { defaultValue: value }) : "—" },
    {
      title: t("actions"), key: "actions", render: (_, item) => {
        const idle = !item.operation_type;
        const canStop = ["completed", "failed", "awaiting_reauthorization"].includes(item.provisioning_status);
        const canResume = ["completed", "failed"].includes(item.provisioning_status) &&
          (item.can_resume ?? user.copilot_authorized);
        const readyForConfirmation = idle && item.provisioning_status === "completed" &&
          item.lifecycle_status === "running" && item.readiness_status === "manual_verification_required";
        return <Space wrap>
          {page === "resources" && item.can_activate &&
            <Button type={item.operation_type ? "default" : "primary"} disabled={busy}
              onClick={() => openActivation(item)}>
              {t(item.operation_type === "activate" ? "activationProgress" : "activate")}
            </Button>}
          {item.can_refresh_status &&
            <Button disabled={busy} onClick={() => mutate(`/api/v1/resources/${item.id}/refresh`)}>{t("refreshStatus")}</Button>}
          {page === "resources" && idle && canStop &&
            item.lifecycle_status === "running" &&
            <Popconfirm title={t("stopConfirm")} okText={t("confirm")} cancelText={t("cancel")}
              onConfirm={() => mutate(`/api/v1/resources/${item.id}/stop`)}>
              <Button disabled={busy}>{t("stop")}</Button>
            </Popconfirm>}
          {page === "resources" && idle && canResume &&
            item.lifecycle_status === "stopped" &&
            <Button disabled={busy} onClick={() => mutate(`/api/v1/resources/${item.id}/resume`)}>{t("resume")}</Button>}
          {readyForConfirmation && <Button disabled={busy} onClick={() => confirmReady(item)}>{t("confirmReady")}</Button>}
          {page === "adminResources" && idle && item.failed_operation_type &&
            item.failed_operation_type !== "activate" &&
            item.provisioning_status !== "needs_reconciliation" &&
            (item.failed_operation_type !== "initialize" || item.lifecycle_status === "running") &&
            <Button disabled={busy} onClick={() => mutate(`/api/v1/admin/resources/${item.id}/retry`)}>{t("retry")}</Button>}
          {page === "adminResources" && idle && item.provisioning_status === "needs_reconciliation" &&
            item.failed_operation_type === "create" && !item.azure_sandbox_id && item.operation_id &&
            <Button disabled={busy} onClick={() => {
              reconciliationForm.resetFields(); setReconciliation(item);
            }}>{t("reconcileCreate")}</Button>}
          {page === "adminResources" && idle && item.lifecycle_status !== "deleted" &&
            item.provisioning_status !== "needs_reconciliation" &&
            <Button danger disabled={busy} onClick={() => confirmDelete(item)}>{t("deleteResource")}</Button>}
        </Space>;
      },
    },
  ];

  const auditColumns = [
    { title: t("actor"), dataIndex: "actor", key: "actor" },
    { title: t("action"), dataIndex: "action", key: "action" },
    { title: t("target"), key: "target", render: (_, item) => `${item.target_type} / ${item.target_id}` },
    { title: t("reason"), dataIndex: "reason", key: "reason", render: (value) => value || "—" },
    { title: t("date"), dataIndex: "created_at", key: "date" },
  ];

  const isResources = page === "resources" || page === "adminResources";
  const columns = page === "audit" ? auditColumns : isResources ? resourceColumns : requestColumns;
  const resourceDetails = (item) => <div className="resource-details" style={{ padding: "8px 16px" }}>
    <p>{t("requestId")}: <code>{item.request_id}</code></p>
    {item.operation_id && <p>{t("operationId")}: <code>{item.operation_id}</code></p>}
    {item.azure_sandbox_id && <p>Azure Sandbox ID: <code>{item.azure_sandbox_id}</code></p>}
    {item.user_error_message && <Alert type="warning" showIcon message={
      item.last_error_code
        ? resourceError(item.last_error_code, item.user_error_message)
        : item.user_error_message
    } />}
    {item.operation_stage === "refresh_failed" && <Alert type="warning" showIcon message={t("refreshFailed")} />}
    {item.diagnostic_details && <p>{t("diagnostics")}: {item.diagnostic_details}</p>}
    {item.manual_readiness_at && <p>{t("confirmationTime")}: {item.manual_readiness_at}</p>}
    {item.device_auth_status && item.device_auth_status !== "legacy" &&
      <p>{t("identityVerification")}: <strong>{t("identityNotVerified")}</strong></p>}
    <p>{t("connectionGuide", { name: item.environment_name })}{" "}
      <a href="https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/customize-cloud-agent/create-a-custom-environment"
        target="_blank" rel="noopener noreferrer">{t("officialGuide")}</a>
    </p>
  </div>;

  return <ConfigProvider theme={{ token: { colorPrimary: "#b1f365", borderRadius: 4, fontFamily: "'Trebuchet MS', 'Microsoft YaHei', sans-serif" } }}>
    <div className="app-shell">
      <header className="topbar">
        <div className="brand"><span className="brand-mark">S<span>/</span></span><div>SANDBOX <b>CONTROL</b><small>DEVELOPER ENVIRONMENTS</small></div></div>
        <div className="header-right">
          <span className="topbar-note">{t("localWarning")}</span>
          <button className="language" onClick={() => i18n.changeLanguage(i18n.language === "zh" ? "en" : "zh")}><GlobalOutlined /> {i18n.language === "zh" ? "EN" : "中文"}</button>
          {user && <button className="language" disabled={busy} onClick={signOut}><LogoutOutlined /> {t("signOut")}</button>}
        </div>
      </header>
      {loading ? <div className="loading"><Spin size="large" /></div> : !user ? <main className="landing">
        <div className="landing-copy"><div className="eyebrow"><span /> ENVIRONMENT ACCESS / 01</div><h1>{t("title")}</h1>
          <p>{t("subtitle")}</p><a className="login-button" href="/api/auth/github"><GithubOutlined /> {t("signIn")} <ArrowRightOutlined /></a>
          <div className="landing-note"><span>↳</span> {t("note")}</div></div>
        <div className="landing-art" aria-hidden="true"><div className="orbital orbital-one" /><div className="orbital orbital-two" /><div className="art-square"><span>01</span><strong>YOUR<br />NEXT<br />IDEA_</strong><small>ISOLATED BY DESIGN</small></div><div className="art-label">COMPUTE / ON DEMAND</div></div>
      </main> : <main className="workspace">
        <aside className="sidebar">
          <div className="side-label">CONTROL / 01</div>
          <button className={page === "requests" ? "nav active" : "nav"} onClick={() => navigate("requests")}><span>01</span>{t("requests")}</button>
          <button className={page === "resources" ? "nav active" : "nav"} onClick={() => navigate("resources")}><span>02</span>{t("resources")}</button>
          {user.is_admin && <><div className="side-label admin-label">ADMIN / 02</div>
            <button className={page === "admin" ? "nav active" : "nav"} onClick={() => navigate("admin")}><span>03</span>{t("admin")}</button>
            <button className={page === "adminResources" ? "nav active" : "nav"} onClick={() => navigate("adminResources")}><span>04</span>{t("adminResources")}</button>
            <button className={page === "audit" ? "nav active" : "nav"} onClick={() => navigate("audit")}><span>05</span>{t("audit")}</button></>}
          <div className="identity"><div className="avatar">{user.login.charAt(0).toUpperCase()}</div><div><strong>{user.login}</strong><small>{t(user.is_admin ? "adminRole" : "userRole")}</small></div></div>
        </aside>
        <section className="content"><div className="content-heading"><div><div className="eyebrow"><span /> {t("overview")}</div><h2>{t("welcome")}, <em>{user.login}</em></h2><p>{t("welcomeText")}</p></div><div className="heading-number">/ 01</div></div>
          <Alert className="alert" type="warning" showIcon
            message={t(user.pat_activation_available ? "patDeliveryNotice" : "deliveryBlocked")}
            description={t("costWarning")} />
          {page === "requests" && <><div className="section-title"><div><span className="section-index">01 / REQUEST</span><h3>{t("requestTitle")}</h3><p>{t("requestDescription")}</p></div></div>
            <div className="type-grid"><div className="type-card selected"><div className="type-top"><span>01 / COPILOT</span><Tag color="green">{t("select")}</Tag></div><strong>Copilot Sandbox</strong><p>GitHub Copilot · Azure ACA</p></div><div className="type-card inactive"><div className="type-top"><span>02 / EDITOR</span><Tag>{t("coming")}</Tag></div><strong>VS Code Sandbox</strong><p>Visual Studio Code · Azure ACA</p></div></div>
            <Alert className="auth-alert" type="info" showIcon message={t("authorizationAfterApproval")} />
            <Form form={form} layout="vertical" onFinish={async (values) => { if (await mutate("/api/v1/requests", values)) form.resetFields(); }}><Form.Item label={t("purpose")} name="purpose" rules={[{ required: true, whitespace: true, message: t("purposeRequired") }]}><Input.TextArea rows={3} maxLength={4000} placeholder={t("purposePlaceholder")} /></Form.Item><Button type="primary" htmlType="submit" loading={busy}>{t("submit")} <ArrowRightOutlined /></Button></Form></>}
          <div className="section-title table-heading"><div><span className="section-index">02 / {page.toUpperCase()}</span><h3>{t(page === "requests" ? "listTitle" : page)}</h3>{page === "requests" && <p>{t("listDescription")}</p>}{isResources && <p>{t("resourceDescription")}</p>}</div></div>
          <Table rowKey="id" columns={columns} dataSource={rows} loading={listLoading} pagination={false}
            expandable={isResources ? { expandedRowRender: resourceDetails } : undefined}
            locale={{ emptyText: t(page === "audit" ? "noAudit" : isResources ? "noResources" : page === "admin" ? "noAdminRequests" : "noRequests") }}
            scroll={{ x: true }} />
          <div className="list-controls" style={{ display: "flex", gap: 12, alignItems: "center", justifyContent: "flex-end", marginTop: 16 }}><Button disabled={offset === 0 || listLoading} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>{t("previous")}</Button>
            <span>{t("pageNumber", { number: Math.floor(offset / PAGE_SIZE) + 1 })}</span>
            <Button disabled={rows.length < PAGE_SIZE || listLoading} onClick={() => setOffset(offset + PAGE_SIZE)}>{t("next")}</Button></div>
        </section></main>}
      <footer><span>SANDBOX CONTROL</span><span>GITHUB × AZURE / POC</span></footer>
      <Modal title={t("review")} open={!!selected} onCancel={() => setSelected(null)} footer={null} destroyOnClose>
        <Form form={reviewForm} layout="vertical" onFinish={submitReview}>
          <Space><Button type={decision === "approve" ? "primary" : "default"} onClick={() => setDecision("approve")}>{t("approve")}</Button><Button danger type={decision === "reject" ? "primary" : "default"} onClick={() => setDecision("reject")}>{t("reject")}</Button></Space>
          {decision === "approve" && <Form.Item label={t("name")} name="environment_name"><Input disabled={busy} placeholder={t("optionalName")} /></Form.Item>}
          <Form.Item label={t("reason")} name="reason" rules={decision === "reject" ? [{ required: true, whitespace: true, message: t("reasonRequired") }] : []}><Input.TextArea rows={3} /></Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>{t("confirm")}</Button>
        </Form>
      </Modal>
      <Modal title={t("reconcileCreate")} open={!!reconciliation} onCancel={() => setReconciliation(null)} footer={null} destroyOnClose>
        <Alert type="warning" showIcon message={t("reconcileWarning")} description={t("reconcileDescription")} />
        {reconciliation && <p>{t("reconcileLabels")}: <code>platform-resource={reconciliation.id}</code>
          <br /><code>platform-operation={reconciliation.operation_id}</code></p>}
        <Form form={reconciliationForm} layout="vertical" onFinish={submitReconciliation}>
          <Form.Item label={t("candidateSandboxId")} name="azure_sandbox_id"
            rules={[{ required: true, whitespace: true, message: t("candidateRequired") }]}>
            <Input maxLength={255} autoComplete="off" />
          </Form.Item>
          <Form.Item name="confirmed" valuePropName="checked"
            rules={[{ validator: (_, value) => value === true ? Promise.resolve() : Promise.reject(new Error(t("evidenceRequired"))) }]}>
            <Checkbox>{t("reconcileConfirmed")}</Checkbox>
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>{t("reconcileVerify")}</Button>
        </Form>
      </Modal>
      <Modal title={t("activationTitle")} open={!!activation} onCancel={closeActivation} footer={null} destroyOnClose>
        {activation && <div className="activation-panel">
          <div className="activation-heading">
            <span className="activation-index">{user?.pat_activation_available ? "01 / COPILOT PAT" : "01 / COPILOT DEVICE LOGIN"}</span>
            <strong>{activation.environment_name}</strong>
          </div>
          <Alert type="warning" showIcon message={t("sameAccountTitle")}
            description={t(user?.pat_activation_available ? "patSameAccountDescription" : "sameAccountDescription", { login: user?.login })} />
          <p className="activation-note">{t(user?.pat_activation_available ? "patIdentityNotVerified" : "identityNotVerifiedDescription")}</p>
          {!user?.activation_available && !user?.pat_activation_available && <Alert type="info" showIcon message={t("activationUnavailableNotice")} />}
          {activationError && <Alert type="error" showIcon message={
            t(`errors.${activationError.code}`, { defaultValue: activationError.message })
          } />}
          {!activationStatus && !activationError && <Spin />}
          {activationStatus && <>
            <div className="activation-status">
              <span>{t(user?.pat_activation_available ? "patActivationState" : "activationState")}</span>
              <strong>{t(`deviceStates.${activationStatus.device_auth_status}`, { defaultValue: activationStatus.device_auth_status })}</strong>
            </div>
            {activationStatus.last_error_code && <Alert type="warning" showIcon message={
              resourceError(activationStatus.last_error_code, t("activationFailed"))
            } />}
            {activationStatus.device_auth_status === "awaiting_user" && activationStatus.user_code &&
              (/^[A-Z0-9]{4}-[A-Z0-9]{4}$/.test(activationStatus.user_code) &&
               activationStatus.verification_uri === "https://github.com/login/device" &&
               Date.parse(activationStatus.expires_at) > Date.now()
                ? <div className="activation-code-card">
                  <span>{t("deviceCodeLabel")}</span>
                  <strong className="activation-code">{activationStatus.user_code}</strong>
                  <p>{t("deviceCodeInstructions")}</p>
                  <a href="https://github.com/login/device" target="_blank" rel="noopener noreferrer">
                    {t("openGitHubDevice")} <ArrowRightOutlined />
                  </a>
                  <small>{t("deviceDeadline", { time: new Date(activationStatus.expires_at).toLocaleTimeString(i18n.language) })}</small>
                </div>
                : <Alert type="error" showIcon message={t("invalidDeviceCode")} />)}
            {activationStatus.operation_type !== "activate" && activationStatus.can_activate && <>
              {user?.pat_activation_available && !activationStatus.pat_credential_reusable &&
                <Input.Password value={pat} onChange={(event) => setPat(event.target.value)}
                  autoComplete="off" placeholder={t("patPlaceholder")} aria-label={t("patPlaceholder")} />}
              {user?.pat_activation_available && activationStatus.pat_credential_reusable &&
                <p className="activation-note">{t("patCredentialReuse")}</p>}
              <Checkbox checked={activationConfirmed} onChange={(event) => setActivationConfirmed(event.target.checked)}>
                {t("sameAccountConfirm")}
              </Checkbox>
              <Button type="primary" loading={busy}
                disabled={!activationConfirmed || !(user?.activation_available || user?.pat_activation_available)
                  || (user?.pat_activation_available && !activationStatus.pat_credential_reusable && !pat)}
                onClick={() => changeActivation()}>{t("startActivation")}</Button>
            </>}
            {activationStatus.can_cancel && <Popconfirm title={t("cancelActivationConfirm")}
              okText={t("confirm")} cancelText={t("cancel")} onConfirm={() => changeActivation("/cancel")}>
              <Button disabled={busy}>{t("cancelActivation")}</Button>
            </Popconfirm>}
            {activationStatus.provisioning_status === "completed" &&
              <Alert type="info" showIcon message={t("activationConnectNext")} />}
          </>}
        </div>}
      </Modal>
    </div>
  </ConfigProvider>;
}

createRoot(document.getElementById("root")).render(<App />);
