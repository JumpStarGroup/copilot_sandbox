import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Alert, Button, Checkbox, ConfigProvider, Form, Input, Modal, Popconfirm,
  Select, Space, Spin, Table, Tag, message,
} from "antd";
import { ArrowRightOutlined, GithubOutlined, GlobalOutlined, LogoutOutlined } from "@ant-design/icons";
import { useTranslation } from "react-i18next";
import "./i18n";
import "./style.css";
import WechatBindings from "./WechatBindings";
import KeepaliveAdmin from "./KeepaliveAdmin";

const PAGE_SIZE = 20;
const endpoints = {
  requests: "/api/v1/requests",
  resources: "/api/v1/resources",
  admin: "/api/v1/admin/requests",
  adminRequests: "/api/v1/admin/requests",
  adminResources: "/api/v1/admin/resources",
  audit: "/api/v1/admin/audit-events",
};

async function api(path, options = {}) {
  const { listMeta, ...fetchOptions } = options;
  const response = await fetch(path, { credentials: "same-origin", ...fetchOptions });
  if (!response.headers.get("content-type")?.includes("application/json")) {
    const error = new Error(`Invalid API response (HTTP ${response.status})`);
    if (!response.ok) error.status = response.status;
    throw error;
  }
  let body;
  try {
    body = await response.json();
  } catch {
    const error = new Error(`Invalid API JSON (HTTP ${response.status})`);
    if (!response.ok) error.status = response.status;
    throw error;
  }
  if (!response.ok) {
    const error = new Error(body.message || body.error || `HTTP ${response.status}`);
    error.code = body.error;
    error.status = response.status;
    throw error;
  }
  if (listMeta) {
    const header = response.headers.get("X-Total-Count");
    if (!Array.isArray(body) || !/^\d+$/.test(header || "") || !Number.isSafeInteger(Number(header))) {
      const error = new Error("Administrator list metadata is missing or invalid.");
      error.code = "admin_metadata_invalid";
      throw error;
    }
    if (Number(header) < body.length) {
      const error = new Error("Administrator total count is inconsistent with the page.");
      error.code = "admin_metadata_invalid";
      throw error;
    }
    return { rows: body, total: Number(header) };
  }
  return body;
}

function apiWithTimeout(path, options = {}, timeoutMs = 30000) {
  const controller = new AbortController();
  const externalSignal = options.signal;
  const abortWithExternalSignal = () => controller.abort(externalSignal.reason);
  externalSignal?.addEventListener("abort", abortWithExternalSignal, { once: true });
  if (externalSignal?.aborted) abortWithExternalSignal();
  const timeout = setTimeout(() => controller.abort(new DOMException("Request timed out", "TimeoutError")), timeoutMs);
  return api(path, { ...options, signal: controller.signal }).finally(() => {
    clearTimeout(timeout);
    externalSignal?.removeEventListener("abort", abortWithExternalSignal);
  });
}

function isResourceOperationActive(item) {
  return ["refresh", "activate", "update_pat"].includes(item?.operation_type)
    || item?.operation_stage === "pat_credential_in_flight";
}

function operationStageKey(item) {
  const { operation_type: operation, operation_stage: stage, device_auth_status: deviceStatus } = item || {};
  if (operation === "refresh" && stage === "queued") return "refreshQueued";
  if (stage === "pat_credential_in_flight") return "patCredentialSubmitting";
  if (stage === "pat_credential_check") return "patCredentialChecking";
  if (stage === "pat_update_credential_in_flight") return "patCredentialSubmitting";
  if (stage === "pat_update_credential_check") return "patCredentialChecking";
  if (["pat_update_prepare", "pat_update_resume_in_flight", "pat_update_awaiting_running"].includes(stage)) return "patUpdatePreparing";
  if (["pat_update_verify", "pat_update_verify_in_flight"].includes(stage)) return "patUpdateChecking";
  if (operation === "activate" && stage === "queued") return "activationQueued";
  if (stage === "create_in_flight") return "sandboxCreating";
  if (operation === "activate" && stage === "awaiting_running") return "sandboxStarting";
  if (stage === "device_start" || stage === "device_start_in_flight") return "deviceFlowStarting";
  if (stage === "device_poll" && deviceStatus === "awaiting_user") return "activationNeedsUser";
  if (stage === "device_poll") return "deviceAuthorizationChecking";
  if (["host_start", "pat_host_start", "host_start_in_flight"].includes(stage)) return "hostInitializing";
  if (["cancel_device", "device_cancel_in_flight", "expire_device"].includes(stage)) return "deviceAuthorizationFinishing";
  return null;
}

const adminPages = ["admin", "adminRequests", "adminResources", "keepalive"];
const adminOrders = {
  status: ["pending", "approved", "rejected", "withdrawn"],
  sandbox_type: ["copilot", "vscode"],
  provisioning_status: ["awaiting_activation", "awaiting_delivery", "queued", "creating", "initializing",
    "awaiting_reauthorization", "needs_reconciliation", "failed", "completed"],
  lifecycle_status: ["starting", "running", "stopping", "stopped", "resuming", "disabled", "deleting", "deleted"],
  readiness_status: ["not_checked", "not_ready", "manual_verification_required", "ready"],
};
const emptyAdminQueries = () => Object.fromEntries(adminPages.map((key) => [key, { offset: 0 }]));

function AzureSandboxIdentity({ sandboxId, creationStatus }) {
  const { t } = useTranslation();
  const [copying, setCopying] = useState(false);
  const hasId = typeof sandboxId === "string" && sandboxId.trim() !== "";
  const showId = hasId && ["created", "deleted"].includes(creationStatus);
  const missingIdState = sandboxId === null && ["not_created", "creating", "unknown"].includes(creationStatus)
    ? creationStatus : "unavailable";

  async function copyId() {
    if (copying) return;
    setCopying(true);
    try {
      if (!window.isSecureContext || typeof navigator.clipboard?.writeText !== "function") {
        message.error(t("azureSandboxIdCopyFailed"));
        return;
      }
      await navigator.clipboard.writeText(sandboxId);
      message.success(t("azureSandboxIdCopied"));
    } catch {
      message.error(t("azureSandboxIdCopyFailed"));
    } finally {
      setCopying(false);
    }
  }

  return <p className="resource-identity">
    {t(showId && creationStatus === "deleted" ? "historicalAzureSandboxId" : "azureSandboxId")}:{" "}
    {showId ? <>
      <code>{sandboxId}</code>{" "}
      <Button size="small" disabled={copying} onClick={copyId}>{t("copyAzureSandboxId")}</Button>
    </> : t(`azureSandboxIdStates.${missingIdState}`)}
  </p>;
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
  const [activationResource, setActivationResource] = useState(null);
  const [activationStatus, setActivationStatus] = useState(null);
  const [activationError, setActivationError] = useState(null);
  const [activationReadUnavailable, setActivationReadUnavailable] = useState(false);
  const [activationConfirmed, setActivationConfirmed] = useState(false);
  const [pat, setPat] = useState("");
  const [patRenewal, setPatRenewal] = useState(null);
  const [wechatResource, setWechatResource] = useState(null);
  const wechatRequestKeys = React.useRef(new Map());
  const [patRenewalStatus, setPatRenewalStatus] = useState(null);
  const [patRenewalReadError, setPatRenewalReadError] = useState(null);
  const [patRenewalInput, setPatRenewalInput] = useState("");
  const [patRenewalConfirmed, setPatRenewalConfirmed] = useState(false);
  const [activationVersion, setActivationVersion] = useState(0);
  const [decision, setDecision] = useState("approve");
  const [busy, setBusy] = useState(false);
  const [adminQueries, setAdminQueries] = useState(emptyAdminQueries);
  const [adminResult, setAdminResult] = useState(null);
  const [applicantInput, setApplicantInput] = useState("");
  const [applicantOffset, setApplicantOffset] = useState(0);
  const [applicants, setApplicants] = useState(null);
  const [candidateRetry, setCandidateRetry] = useState(0);
  const [adminDetailId, setAdminDetailId] = useState(null);
  const [adminDetail, setAdminDetail] = useState(null);
  const adminSequence = React.useRef(0);
  const candidateSequence = React.useRef(0);
  const detailSequence = React.useRef(0);
  const reviewSequence = React.useRef(0);
  const [resourceFeedback, setResourceFeedback] = useState({});
  const [resourceListReadUnavailable, setResourceListReadUnavailable] = useState(false);
  const resourceFeedbackRef = React.useRef({});
  const resourceSubmitLocks = React.useRef(new Set());
  const requestSequence = React.useRef(0);
  const [form] = Form.useForm();
  const [reviewForm] = Form.useForm();
  const [reconciliationForm] = Form.useForm();
  const isAdminPage = adminPages.includes(page);
  const adminQuery = adminQueries[page] || {};
  const adminQueryKey = JSON.stringify([page, adminQuery]);

  useEffect(() => {
    if (!user) {
      setWechatResource(null);
      wechatRequestKeys.current.clear();
    }
  }, [user]);

  function clearAdminAccess(error) {
    adminSequence.current += 1;
    candidateSequence.current += 1;
    detailSequence.current += 1;
    reviewSequence.current += 1;
    setAdminResult(null);
    setApplicants(null);
    setApplicantInput("");
    setApplicantOffset(0);
    setAdminQueries(emptyAdminQueries());
    setAdminDetailId(null);
    setAdminDetail(null);
    setSelected(null);
    setReconciliation(null);
    reviewForm.resetFields();
    reconciliationForm.resetFields();
    if (error?.status === 401) {
      setUser(null);
      closeActivation();
      closePatRenewal();
    } else if (error?.status === 403) {
      setUser((current) => current && { ...current, is_admin: false });
      setPage("requests");
    }
  }

  function changeAdminQuery(patch, target = page) {
    adminSequence.current += 1;
    setAdminResult(null);
    setAdminQueries((current) => ({ ...current, [target]: { ...current[target], offset: 0, ...patch } }));
  }

  function locateRelated(target, field, id) {
    adminSequence.current += 1;
    setAdminResult(null);
    setAdminQueries((current) => ({ ...current, [target]: { offset: 0, [field]: id } }));
    setApplicantInput("");
    setAdminDetailId(null);
    setPage(target);
  }

  const showError = (prefix, error) => {
    const detail = error.code ? t(`errors.${error.code}`, { defaultValue: error.message }) : error.message;
    message.error(`${t(prefix)}: ${detail}`);
  };

  function updateResourceFeedback(resourceId, value) {
    const previous = resourceFeedbackRef.current[resourceId];
    const next = typeof value === "function" ? value(previous) : value;
    const updated = { ...resourceFeedbackRef.current };
    if (next) updated[resourceId] = next;
    else delete updated[resourceId];
    resourceFeedbackRef.current = updated;
    setResourceFeedback(updated);
  }

  function reconcileResourceSnapshots(items) {
    for (const item of items) {
      const current = resourceFeedbackRef.current[item.id];
      const active = isResourceOperationActive(item);
      if (!current) {
        if (active) {
          resourceSubmitLocks.current.add(item.id);
          updateResourceFeedback(item.id, {
            phase: "tracking",
            action: item.operation_type || "activate",
            operationId: item.operation_id || null,
            snapshot: item,
          });
        }
        continue;
      }

      if (current.phase === "submitting") continue;
      if (current.phase === "outcome_unknown") {
        if (active && item.operation_id && item.operation_id !== current.beforeOperationId) {
          updateResourceFeedback(item.id, {
            ...current, phase: "tracking", operationId: item.operation_id, snapshot: item, adopted: true,
          });
        } else if (!active && item.operation_id && item.operation_id !== current.beforeOperationId) {
          resourceSubmitLocks.current.delete(item.id);
          updateResourceFeedback(item.id, null);
        }
        continue;
      }

      if (current.operationId && item.operation_id === current.operationId) {
        if (active) {
          updateResourceFeedback(item.id, { ...current, snapshot: item, readUnavailable: false });
        } else {
          resourceSubmitLocks.current.delete(item.id);
          updateResourceFeedback(item.id, null);
        }
      } else if (item.operation_id && item.operation_id !== current.operationId) {
        resourceSubmitLocks.current.delete(item.id);
        updateResourceFeedback(item.id, null);
      }
    }
  }

  function applyResourceSnapshot(item) {
    if (!item?.id) return;
    setRows((current) => current.map((row) => row.id === item.id ? item : row));
    reconcileResourceSnapshots([item]);
  }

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
    if (!user || isAdminPage) return undefined;
    let active = true;
    let timer;
    let controller;
    async function load() {
      try {
        controller = new AbortController();
        const path = `${endpoints[page]}?limit=${PAGE_SIZE}&offset=${offset}`;
        const data = page === "resources"
          ? await apiWithTimeout(path, { cache: "no-store", signal: controller.signal })
          : await api(path);
        if (active) {
          setRows(data);
          if (page === "resources") {
            setResourceListReadUnavailable(false);
            reconcileResourceSnapshots(data);
          }
        }
      } catch (error) {
        if (active && page === "resources") setResourceListReadUnavailable(true);
        else if (active) showError("loadError", error);
      } finally {
        if (active) setListLoading(false);
        if (active) timer = setTimeout(load, 15000);
      }
    }
    setListLoading(true);
    load();
    return () => {
      active = false;
      clearTimeout(timer);
      controller?.abort();
    };
  }, [user, page, offset, refreshKey]);

  useEffect(() => {
    if (!user?.is_admin || !isAdminPage || page === "keepalive") return undefined;
    const sequence = ++adminSequence.current;
    let active = true;
    let timer;
    let controller;
    async function load() {
      controller = new AbortController();
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(adminQuery.offset || 0) });
      if (page === "admin") params.set("status", "pending");
      if (page === "adminResources") params.set("created_only", "true");
      for (const [key, value] of Object.entries(adminQuery)) {
        if (key === "offset" || key === "ownerLabel" || value == null || value === "") continue;
        if (Array.isArray(value)) value.forEach((item) => params.append(key, item));
        else params.set(key, String(value));
      }
      try {
        const data = await apiWithTimeout(`${endpoints[page]}?${params}`, {
          listMeta: true, cache: "no-store", signal: controller.signal,
        });
        if (!active || sequence !== adminSequence.current) return;
        const lastOffset = data.total ? Math.floor((data.total - 1) / PAGE_SIZE) * PAGE_SIZE : 0;
        if ((adminQuery.offset || 0) > lastOffset) {
          changeAdminQuery({ offset: lastOffset });
          return;
        }
        setAdminResult({ key: adminQueryKey, ...data, status: "success" });
      } catch (error) {
        if (!active || sequence !== adminSequence.current) return;
        if ([401, 403].includes(error.status)) { clearAdminAccess(error); return; }
        setAdminResult((previous) => ({
          ...(previous?.key === adminQueryKey ? previous : { rows: [], total: null }),
          key: adminQueryKey, status: "error", error,
        }));
      } finally {
        if (active && sequence === adminSequence.current) timer = setTimeout(load, 15000);
      }
    }
    load();
    return () => { active = false; clearTimeout(timer); controller?.abort(); };
  }, [user, page, adminQueryKey, refreshKey]);

  useEffect(() => {
    if (!user?.is_admin || !isAdminPage || page === "keepalive") return undefined;
    const sequence = ++candidateSequence.current;
    let active = true;
    const controller = new AbortController();
    setApplicants(null);
    const timer = setTimeout(async () => {
      const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(applicantOffset) });
      if (applicantInput.trim()) params.set("q", applicantInput.trim());
      try {
        const data = await apiWithTimeout(`/api/v1/admin/applicants?${params}`, {
          listMeta: true, cache: "no-store", signal: controller.signal,
        });
        if (active && sequence === candidateSequence.current) setApplicants({ ...data, status: "success" });
      } catch (error) {
        if (!active || sequence !== candidateSequence.current) return;
        if ([401, 403].includes(error.status)) { clearAdminAccess(error); return; }
        setApplicants({ status: "error", error, rows: [] });
      }
    }, 250);
    return () => { active = false; clearTimeout(timer); controller.abort(); };
  }, [user, page, applicantInput, applicantOffset, candidateRetry]);

  useEffect(() => {
    if (!adminDetailId || !user?.is_admin) return undefined;
    const sequence = ++detailSequence.current;
    let active = true;
    const controller = new AbortController();
    setAdminDetail(null);
    apiWithTimeout(`/api/v1/resources/${adminDetailId}`, { cache: "no-store", signal: controller.signal })
      .then((item) => {
        if (active && sequence === detailSequence.current) setAdminDetail({ item, status: "success" });
      }).catch((error) => {
        if (!active || sequence !== detailSequence.current) return;
        if ([401, 403].includes(error.status)) { clearAdminAccess(error); return; }
        setAdminDetail({ status: "error", error });
      });
    return () => { active = false; controller.abort(); };
  }, [adminDetailId, user, refreshKey]);

  useEffect(() => {
    if (!activation) return undefined;
    let active = true;
    let timer;
    let wasActive = false;
    const controller = new AbortController();
    async function loadActivation() {
      try {
        const status = await apiWithTimeout(
          `/api/v1/resources/${activation.id}/activation`,
          { cache: "no-store", signal: controller.signal },
        );
        if (!active) return;
        setActivationStatus(status);
        setActivationError(null);
        setActivationReadUnavailable(false);
        const operationActive = status.operation_type === "activate"
          || status.operation_stage === "pat_credential_in_flight";
        if (operationActive) {
          wasActive = true;
          if (resourceFeedbackRef.current[activation.id]?.phase === "outcome_unknown") {
            const resource = await apiWithTimeout(
              `/api/v1/resources/${activation.id}`,
              { cache: "no-store", signal: controller.signal },
            );
            if (!active) return;
            setActivationResource(resource);
            applyResourceSnapshot(resource);
          }
          updateResourceFeedback(activation.id, (current) => current && current.phase === "outcome_unknown"
            ? current
            : {
              ...(current || {}),
              phase: "tracking",
              action: "activate",
              operationId: current?.operationId || activationResource?.operation_id || null,
              snapshot: current?.snapshot || activationResource,
            });
          resourceSubmitLocks.current.add(activation.id);
          timer = setTimeout(loadActivation, 2000);
        } else if (wasActive || !activationResource) {
          const resource = await apiWithTimeout(
            `/api/v1/resources/${activation.id}`,
            { cache: "no-store", signal: controller.signal },
          );
          if (!active) return;
          setActivationResource(resource);
          applyResourceSnapshot(resource);
          setRefreshKey((value) => value + 1);
        }
      } catch (error) {
        if (!active) return;
        if ([403, 404].includes(error.status)) {
          updateResourceFeedback(activation.id, null);
          resourceSubmitLocks.current.delete(activation.id);
          setActivationStatus(null);
          setActivationResource(null);
          setActivationError(error);
          setActivationReadUnavailable(false);
          return;
        }
        if (error.status === 401) {
          setActivationError(error);
          setActivationReadUnavailable(false);
          setActivationStatus((current) => current && { ...current, user_code: undefined });
          return;
        }
        setActivationStatus((current) => current && { ...current, user_code: undefined });
        setActivationReadUnavailable(true);
        timer = setTimeout(loadActivation, 15000);
      }
    }
    loadActivation();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [activation?.id, activationVersion]);

  function closeActivation() {
    if (activation?.id) {
      setActivationStatus(null);
      setActivationReadUnavailable(false);
    }
    setActivation(null);
    setActivationError(null);
    setActivationConfirmed(false);
    setPat("");
  }

  function closePatRenewal() {
    setPatRenewal(null);
    setPatRenewalStatus(null);
    setPatRenewalInput("");
    setPatRenewalConfirmed(false);
    setPatRenewalReadError(null);
  }

  function openPatRenewal(item) {
    setPatRenewalInput("");
    setPatRenewalConfirmed(false);
    setPatRenewalStatus(null);
    setPatRenewalReadError(null);
    setPatRenewal(item);
  }

  useEffect(() => {
    if (!patRenewal || !user) return undefined;
    let active = true;
    let timer;
    const controller = new AbortController();
    async function read() {
      try {
        const status = await apiWithTimeout(`/api/v1/resources/${patRenewal.id}/pat`,
          { cache: "no-store", signal: controller.signal });
        if (!active) return;
        if (typeof status.can_update_pat !== "boolean" || typeof status.pat_update_status !== "string") {
          throw new Error(t("patUpdateVersionUnavailable"));
        }
        setPatRenewalStatus(status);
        setPatRenewalReadError(null);
        applyResourceSnapshot(status);
      } catch (error) {
        if (active) {
          setPatRenewalReadError(error);
          setPatRenewalInput("");
        }
      } finally {
        if (active) timer = setTimeout(read, 3000);
      }
    }
    read();
    return () => { active = false; clearTimeout(timer); controller.abort(); };
  }, [patRenewal?.id, user, refreshKey]);

  async function submitPatRenewal() {
    if (!patRenewalStatus?.can_update_pat || !patRenewalConfirmed || patRenewalReadError) return;
    const operation = submitResourceOperation({
      resourceId: patRenewal.id, action: "update_pat",
      path: `/api/v1/resources/${patRenewal.id}/pat`,
      body: { confirmed: true, pat: patRenewalInput },
      beforeOperationId: patRenewalStatus.operation_id,
    });
    setPatRenewalInput("");
    setPatRenewalConfirmed(false);
    await operation;
  }

  function openActivation(item) {
    setActivationStatus(null);
    setActivationError(null);
    setActivationReadUnavailable(false);
    setActivationConfirmed(false);
    setPat("");
    setActivationResource(Object.hasOwn(item, "provisioning_status") ? item : null);
    if (isResourceOperationActive(item)) {
      resourceSubmitLocks.current.add(item.id);
      updateResourceFeedback(item.id, (current) => current || {
        phase: "tracking",
        action: item.operation_type || "activate",
        operationId: item.operation_id || null,
        snapshot: item,
      });
    }
    setActivation(item);
  }

  async function submitResourceOperation({ resourceId, action, path, body, beforeOperationId }) {
    if (resourceSubmitLocks.current.has(resourceId)) return false;
    resourceSubmitLocks.current.add(resourceId);
    const requestId = ++requestSequence.current;
    updateResourceFeedback(resourceId, {
      phase: "submitting", action, requestId, beforeOperationId: beforeOperationId || null,
    });
    setActivationError(null);
    try {
      const result = await apiWithTimeout(path, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": user.csrf },
        body: JSON.stringify(body),
      });
      if (resourceFeedbackRef.current[resourceId]?.requestId !== requestId) return false;
      updateResourceFeedback(resourceId, {
        phase: "tracking",
        action,
        requestId,
        beforeOperationId: beforeOperationId || null,
        operationId: result.operation_id || null,
        snapshot: result,
      });
      applyResourceSnapshot(result);
      if (action === "activate" && activation?.id === resourceId) {
        setActivationResource(result);
        setActivationVersion((value) => value + 1);
      }
      setRefreshKey((value) => value + 1);
      return true;
    } catch (error) {
      if (resourceFeedbackRef.current[resourceId]?.requestId !== requestId) return false;
      const definitelyRejected = [400, 401, 403, 404].includes(error.status)
        || ["activation_unavailable", "invalid_pat", "confirmation_required", "pat_credential_failed",
          "device_authorization_required", "pat_update_unavailable", "pat_update_failed",
          "pat_update_preflight_failed", "pat_update_binding_invalid", "azure_configuration_invalid"].includes(error.code)
        || (action === "update_pat" && error.status === 409);
      if (definitelyRejected) {
        resourceSubmitLocks.current.delete(resourceId);
        updateResourceFeedback(resourceId, null);
        if (action === "activate") setActivationError(error);
        else showError("actionError", error);
        if ([401, 403, 404].includes(error.status)) setRefreshKey((value) => value + 1);
        return false;
      }
      updateResourceFeedback(resourceId, {
        phase: "outcome_unknown",
        action,
        requestId,
        beforeOperationId: beforeOperationId || null,
        reason: error.code || "network",
      });
      if (action === "activate") {
        setActivationError(null);
        setActivationReadUnavailable(true);
        setActivationStatus((current) => current && { ...current, user_code: undefined });
        setActivationVersion((value) => value + 1);
      } else {
        setRefreshKey((value) => value + 1);
      }
      return false;
    } finally {
      if (resourceFeedbackRef.current[resourceId]?.phase !== "outcome_unknown"
        && !resourceFeedbackRef.current[resourceId]?.requestId) {
        resourceSubmitLocks.current.delete(resourceId);
      }
    }
  }

  async function changeActivation(action = "") {
    setActivationError(null);
    if (resourceSubmitLocks.current.has(activation.id)) return;
    const operation = submitResourceOperation({
      resourceId: activation.id,
      action: "activate",
      path: `/api/v1/resources/${activation.id}/activation${action}`,
      body: action ? {} : {
        confirmed: true,
        ...(user?.pat_activation_available && !activationStatus?.pat_credential_reusable ? { pat } : {}),
      },
      beforeOperationId: activationResource?.operation_id,
    });
    if (!action && user?.pat_activation_available && !activationStatus?.pat_credential_reusable) setPat("");
    const succeeded = await operation;
    if (succeeded) {
      if (action) setActivationStatus((current) => current && { ...current, user_code: undefined });
    }
  }

  async function refreshResource(item) {
    await submitResourceOperation({
      resourceId: item.id,
      action: "refresh",
      path: `/api/v1/resources/${item.id}/refresh`,
      body: {},
      beforeOperationId: item.operation_id,
    });
  }

  function navigate(nextPage) {
    adminSequence.current += 1;
    candidateSequence.current += 1;
    setAdminResult(null);
    setApplicants(null);
    setApplicantInput("");
    setApplicantOffset(0);
    detailSequence.current += 1;
    reviewSequence.current += 1;
    setAdminDetailId(null);
    setAdminDetail(null);
    setSelected(null);
    setReconciliation(null);
    closePatRenewal();
    if (adminPages.includes(nextPage)) {
      setAdminQueries((current) => ({ ...current, [nextPage]: { ...current[nextPage], offset: 0 } }));
    }
    setListLoading(true);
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
    closePatRenewal();
    setBusy(true);
    try {
      await api("/api/auth/logout", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": user.csrf },
        body: "{}",
      });
      setUser(null);
      clearAdminAccess();
      closeActivation();
      navigate("requests");
    } catch (error) {
      showError("actionError", error);
    } finally {
      setBusy(false);
    }
  }

  async function submitReview(values) {
    const id = selected.id;
    const sequence = reviewSequence.current;
    const queryKey = adminQueryKey;
    const fromQueue = page === "admin";
    setBusy(true);
    try {
      await apiWithTimeout(`/api/v1/admin/requests/${id}/decision`, {
        method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": user.csrf },
        body: JSON.stringify({ decision, reason: values.reason || "", environment_name: values.environment_name || null }),
      });
      if (fromQueue) setAdminResult((current) => current?.key === queryKey
        ? { ...current, rows: current.rows.filter((row) => row.id !== id) } : current);
      if (sequence === reviewSequence.current) {
        setSelected(null);
        reviewForm.resetFields();
      }
      message.success(t("actionAccepted"));
    } catch (error) {
      showError("actionError", error);
      if ([401, 403].includes(error.status)) clearAdminAccess(error);
      // Unknown POST outcomes and conflicts are read back, never automatically resubmitted.
      if (sequence === reviewSequence.current && (error.status === 409 || !error.status || error.status >= 500)) {
        setSelected(null);
      }
    } finally {
      setRefreshKey((value) => value + 1);
      setBusy(false);
    }
  }

  async function openReview(item) {
    const sequence = ++reviewSequence.current;
    reviewForm.resetFields();
    setDecision("approve");
    setSelected(item);
    setBusy(true);
    try {
      const suggestion = await apiWithTimeout(`/api/v1/admin/requests/${item.id}/environment-name-suggestion`,
        { cache: "no-store" });
      if (sequence === reviewSequence.current) reviewForm.setFieldsValue({ environment_name: suggestion.environment_name });
    } catch (error) {
      if (sequence === reviewSequence.current) {
        showError("loadError", error);
        if ([401, 403].includes(error.status)) clearAdminAccess(error);
      }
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

  function resourceOperationFeedback(item) {
    const feedback = resourceFeedback[item.id];
    if (feedback?.phase === "submitting") {
      return <Space size="small" role="status" aria-live="polite">
        <Spin size="small" />{t(feedback.action === "refresh" ? "submittingRefresh"
          : feedback.action === "update_pat" ? "submittingPatUpdate" : "submittingActivation")}
      </Space>;
    }
    if (feedback?.phase === "outcome_unknown") {
      return <Alert className="resource-operation-alert" type="warning" showIcon
        message={t("resourceOutcomeUnknown")}
        action={<Button size="small" onClick={() => setRefreshKey((value) => value + 1)}>{t("readStatusAgain")}</Button>} />;
    }
    if (feedback?.phase === "tracking" && resourceListReadUnavailable) {
      return <Alert className="resource-operation-alert" type="warning" showIcon
        message={t("resourceLatestUnavailable")} description={t("lastKnownStatus")}
        action={<Button size="small" onClick={() => setRefreshKey((value) => value + 1)}>{t("readStatusAgain")}</Button>} />;
    }
    if (item.operation_stage === "refresh_failed") {
      return <span className="resource-operation-error">{t("refreshFailed")}</span>;
    }
    if (isResourceOperationActive(item)) {
      return <Space size="small" role="status" aria-live="polite">
        <Spin size="small" />{t(operationStageKey(item) || "operationStageUnknown")}
      </Space>;
    }
    if (item.pat_update_status && item.pat_update_status !== "not_started") {
      return <Space direction="vertical" size={0}>
        <span>{t("patUpdateCredentialLabel")}: {t(`patUpdateStates.${item.pat_update_status}`)}</span>
        <span>{t("patUpdateVerificationLabel")}: {t(`patVerificationStates.${item.pat_verification_status}`)}</span>
      </Space>;
    }
    return "—";
  }

  function resourceOperationBlocked(item) {
    return Boolean(resourceFeedback[item.id])
      || resourceSubmitLocks.current.has(item.id)
      || isResourceOperationActive(item);
  }

  function activationOperationFeedback(item) {
    const feedback = resourceFeedback[item.id];
    const observedOperation = isResourceOperationActive(activationStatus) ? activationStatus : activationResource;
    if (feedback?.phase === "submitting") {
      return <Space role="status" aria-live="polite">
        <Spin size="small" />{t(feedback.action === "refresh" ? "submittingRefresh" : "submittingActivation")}
      </Space>;
    }
    if (feedback?.phase === "outcome_unknown") {
      return <Alert type="warning" showIcon message={t("resourceOutcomeUnknown")}
        action={<Button size="small" onClick={() => {
          setActivationReadUnavailable(false);
          setActivationVersion((value) => value + 1);
        }}>{t("readStatusAgain")}</Button>} />;
    }
    if (activationReadUnavailable) {
      return <Alert type="warning" showIcon message={t("resourceLatestUnavailable")}
        description={t("lastKnownStatus")}
        action={<Button size="small" onClick={() => {
          setActivationReadUnavailable(false);
          setActivationVersion((value) => value + 1);
        }}>{t("readStatusAgain")}</Button>} />;
    }
    if (isResourceOperationActive(observedOperation)) {
      return <Space role="status" aria-live="polite">
        <Spin size="small" />{t(operationStageKey(observedOperation) || "operationStageUnknown")}
      </Space>;
    }
    if (activationStatus && ["needs_reconciliation", "reconciliation_required"].includes(activationStatus.provisioning_status)) {
      return <Alert type="warning" showIcon message={t("operationNeedsReconciliation")} />;
    }
    if (activationStatus?.provisioning_status === "failed" || activationStatus?.operation_stage === "refresh_failed") {
      return <Alert type="error" showIcon message={t("activationFailed")} />;
    }
    if (activationStatus?.device_auth_status === "awaiting_user") {
      return <Alert type="info" showIcon message={t("activationNeedsUser")} />;
    }
    if (activationStatus?.provisioning_status === "completed") {
      return <Alert type="info" showIcon message={t("activationConnectNext")} />;
    }
    if (feedback?.phase === "tracking") {
      return <p className="resource-operation-note">{t("lastKnownStatus")}</p>;
    }
    return null;
  }

  const requestColumns = [
    ...(isAdminPage ? [{ title: t("owner"), dataIndex: "owner", key: "owner" },
      { title: t("resourceType"), dataIndex: "sandbox_type", key: "sandbox_type", render: (value) =>
        t(`resourceTypes.${adminOrders.sandbox_type.includes(value) ? value : "unknown"}`) }] : []),
    { title: t("purpose"), dataIndex: "purpose", key: "purpose" },
    { title: t(page === "admin" ? "approvalStatus" : page === "adminRequests" ? "requestStatus" : "status"),
      dataIndex: "status", key: "status", render: statusTag },
    ...(page === "admin" ? [] : [
      { title: t("environment"), dataIndex: "environment_name", key: "environment", render: (value) => value || "—" },
      { title: t("delivery"), dataIndex: "delivery_status", key: "delivery", render: (value, item) =>
        page === "adminRequests" ? <>{value ? statusTag(value) : t("notApplicable")}
          <div className="resource-operation-note">{t(`creationStates.${item.sandbox_creation_status}`)}</div></> : statusTag(value) },
    ]),
    { title: t("reason"), key: "reason", render: (_, item) => item.decision_reason || item.delivery_message || "—" },
    ...(isAdminPage ? [{ title: t("recordCreatedAt"), dataIndex: "created_at", key: "created_at" }] : []),
    {
      title: t("actions"), key: "actions", render: (_, item) => {
        if (page === "adminRequests") {
          return <Space wrap>
            {item.status === "pending" && <Button disabled={busy} onClick={() => openReview(item)}>{t("review")}</Button>}
            {item.resource_id && <Button onClick={() => {
              detailSequence.current += 1; setAdminDetail(null); setAdminDetailId(item.resource_id);
            }}>{t("resourceDetails")}</Button>}
            {["created", "deleted"].includes(item.sandbox_creation_status) && <Button onClick={() =>
              locateRelated("adminResources", "resource_id", item.resource_id)}>{t("relatedSandbox")}</Button>}
          </Space>;
        }
        if (page === "requests" && item.status === "approved" && item.resource_id &&
            ["awaiting_activation", "queued", "creating", "initializing", "failed", "awaiting_reauthorization"].includes(item.delivery_status)) {
          return <Button disabled={busy || resourceOperationBlocked({ id: item.resource_id })}
            onClick={() => openActivation({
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
    ...(isAdminPage ? [{ title: t("owner"), dataIndex: "owner", key: "owner" },
      { title: t("resourceType"), dataIndex: "sandbox_type", key: "sandbox_type", render: (value) =>
        t(`resourceTypes.${adminOrders.sandbox_type.includes(value) ? value : "unknown"}`) }] : []),
    { title: t("environment"), dataIndex: "environment_name", key: "environment" },
    { title: t("delivery"), dataIndex: "provisioning_status", key: "delivery", render: statusTag },
    { title: t("lifecycle"), key: "lifecycle", render: (_, item) => <>{statusTag(item.lifecycle_status)}
      {isAdminPage && item.lifecycle_status === "deleted" && <Tag>{t("deletedHistory")}</Tag>}
      {item.operation_stage === "refresh_failed" && <Tag color="red">{t("refreshFailedShort")}</Tag>}</> },
    { title: t(isAdminPage ? "manualConnectionStatus" : "readiness"),
      dataIndex: "readiness_status", key: "readiness", render: statusTag },
    { title: t("operation"), dataIndex: "operation_type", key: "operation", render: (value, item) =>
      page === "resources" ? resourceOperationFeedback(item)
        : value ? t(`operations.${value}`, { defaultValue: value }) : "—" },
    {
      title: t("actions"), key: "actions", render: (_, item) => {
        const idle = !item.operation_type;
        const canStop = ["completed", "failed", "awaiting_reauthorization"].includes(item.provisioning_status);
        const canResume = ["completed", "failed"].includes(item.provisioning_status) &&
          (item.can_resume ?? user.copilot_authorized);
        const readyForConfirmation = idle && item.provisioning_status === "completed" &&
          item.lifecycle_status === "running" && item.readiness_status === "manual_verification_required";
        return <Space wrap>
          {page === "resources" && item.can_manage_wechat &&
            <Button onClick={() => setWechatResource(item)}>{t("wechat.title")}</Button>}
          {page === "resources" && item.pat_update_eligible &&
            <Button disabled={busy} onClick={() => openPatRenewal(item)}>{t("updatePat")}</Button>}
          {page === "resources" && typeof item.can_update_pat !== "boolean" &&
            <span>{t("patUpdateVersionUnavailable")}</span>}
          {page === "resources" && item.can_activate &&
            <Button type={item.operation_type ? "default" : "primary"} disabled={busy || resourceOperationBlocked(item)}
              onClick={() => openActivation(item)}>
              {t(item.operation_type === "activate" ? "activationProgress" : "activate")}
            </Button>}
          {item.can_refresh_status && (page === "resources"
            ? <Button disabled={busy || resourceOperationBlocked(item)}
              loading={resourceFeedback[item.id]?.phase === "submitting" && resourceFeedback[item.id]?.action === "refresh"}
              onClick={() => refreshResource(item)}>{t("refreshStatus")}</Button>
            : <Button disabled={busy} onClick={() => mutate(`/api/v1/resources/${item.id}/refresh`)}>{t("refreshStatus")}</Button>)}
          {page === "resources" && idle && canStop &&
            item.lifecycle_status === "running" &&
            <Popconfirm title={t("stopConfirm")} okText={t("confirm")} cancelText={t("cancel")}
              onConfirm={() => mutate(`/api/v1/resources/${item.id}/stop`)}>
              <Button disabled={busy || resourceOperationBlocked(item)}>{t("stop")}</Button>
            </Popconfirm>}
          {page === "resources" && idle && canResume &&
            item.lifecycle_status === "stopped" &&
            <Button disabled={busy || resourceOperationBlocked(item)} onClick={() => mutate(`/api/v1/resources/${item.id}/resume`)}>{t("resume")}</Button>}
          {readyForConfirmation && <Button disabled={busy || resourceOperationBlocked(item)} onClick={() => confirmReady(item)}>{t("confirmReady")}</Button>}
          {isAdminPage && idle && item.failed_operation_type &&
            !["activate", "update_pat"].includes(item.failed_operation_type) &&
            item.provisioning_status !== "needs_reconciliation" &&
            (item.failed_operation_type !== "initialize" || item.lifecycle_status === "running") &&
            <Button disabled={busy} onClick={() => mutate(`/api/v1/admin/resources/${item.id}/retry`)}>{t("retry")}</Button>}
          {isAdminPage && idle && item.provisioning_status === "needs_reconciliation" &&
            item.failed_operation_type === "create" && !item.azure_sandbox_id && item.operation_id &&
            <Button disabled={busy} onClick={() => {
              reconciliationForm.resetFields(); setReconciliation(item);
            }}>{t("reconcileCreate")}</Button>}
          {isAdminPage && idle && item.lifecycle_status !== "deleted" &&
            item.provisioning_status !== "needs_reconciliation" &&
            <Button danger disabled={busy} onClick={() => confirmDelete(item)}>{t("deleteResource")}</Button>}
          {isAdminPage && <Button onClick={() =>
            locateRelated("adminRequests", "request_id", item.request_id)}>{t("relatedRequest")}</Button>}
        </Space>;
      },
    },
  ];
  if (isAdminPage) resourceColumns.splice(resourceColumns.length - 1, 0,
    { title: t("recordCreatedAt"), dataIndex: "created_at", key: "created_at" });

  const auditColumns = [
    { title: t("actor"), dataIndex: "actor", key: "actor" },
    { title: t("action"), dataIndex: "action", key: "action" },
    { title: t("target"), key: "target", render: (_, item) => `${item.target_type} / ${item.target_id}` },
    { title: t("reason"), dataIndex: "reason", key: "reason", render: (value) => value || "—" },
    { title: t("date"), dataIndex: "created_at", key: "date" },
  ];

  const isResources = page === "resources" || page === "adminResources";
  const sortableFields = isResources
    ? { owner: "owner", sandbox_type: "sandbox_type", delivery: "provisioning_status", lifecycle: "lifecycle_status",
      readiness: "readiness_status", created_at: "created_at" }
    : { owner: "owner", sandbox_type: "sandbox_type", status: "status", created_at: "created_at" };
  const columns = (page === "audit" ? auditColumns : isResources ? resourceColumns : requestColumns).map((column) => {
    const field = sortableFields[column.key];
    return !isAdminPage || !field ? column : {
      ...column, sorter: true,
      sortOrder: adminQuery.sort_by === field ? (adminQuery.sort_order === "asc" ? "ascend" : "descend") : null,
    };
  });
  const currentAdminResult = adminResult?.key === adminQueryKey ? adminResult : null;
  const displayedRows = isAdminPage ? currentAdminResult?.rows || [] : rows;
  const adminFiltered = Object.entries(adminQuery).some(([key, value]) =>
    !["offset", "ownerLabel", "sort_by", "sort_order"].includes(key) &&
    value != null && value !== "" && (!Array.isArray(value) || value.length > 0));
  const enumFields = page === "adminResources"
    ? ["sandbox_type", "provisioning_status", "lifecycle_status", "readiness_status"]
    : page === "adminRequests" ? ["status", "sandbox_type"] : ["sandbox_type"];
  const filterLabels = { sandbox_type: "resourceType", status: "requestStatus",
    provisioning_status: "delivery", lifecycle_status: "lifecycle", readiness_status: "manualConnectionStatus" };
  function clearFilters() {
    adminSequence.current += 1;
    setAdminResult(null);
    setApplicantInput("");
    setAdminQueries((current) => ({ ...current, [page]: { offset: 0 } }));
  }
  const resourceDetails = (item) => <div className="resource-details" style={{ padding: "8px 16px" }}>
    <p className="resource-identity">{t("name")}: <code>{item.environment_name}</code></p>
    <p>{t("platformResourceId")}: <code>{item.id}</code></p>
    <AzureSandboxIdentity sandboxId={item.azure_sandbox_id} creationStatus={item.sandbox_creation_status} />
    <p className="resource-operation-note">{t("azureSandboxIdLocation")}</p>
    <p className="resource-operation-note">{t("patPresetLimits")}</p>
    <p>{t("requestId")}: <code>{item.request_id}</code></p>
    {item.operation_id && <p>{t("operationId")}: <code>{item.operation_id}</code></p>}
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
      <a href="https://code.visualstudio.com/docs/agents/run/remote-agent-sessions#_github-environments"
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
            <button className={page === "adminRequests" ? "nav active" : "nav"} onClick={() => navigate("adminRequests")}><span>04</span>{t("adminRequests")}</button>
            <button className={page === "adminResources" ? "nav active" : "nav"} onClick={() => navigate("adminResources")}><span>05</span>{t("adminResources")}</button>
            <button className={page === "audit" ? "nav active" : "nav"} onClick={() => navigate("audit")}><span>06</span>{t("audit")}</button></>}
          {user.is_admin && <button className={page === "keepalive" ? "nav active" : "nav"}
            onClick={() => navigate("keepalive")}><span>07</span>{t("keepalive.title")}</button>}
          <div className="identity"><div className="avatar">{user.login.charAt(0).toUpperCase()}</div><div><strong>{user.login}</strong><small>{t(user.is_admin ? "adminRole" : "userRole")}</small></div></div>
        </aside>
        <section className="content"><div className="content-heading"><div><div className="eyebrow"><span /> {t("overview")}</div><h2>{t("welcome")}, <em>{user.login}</em></h2><p>{t("welcomeText")}</p></div><div className="heading-number">/ 01</div></div>
          <Alert className="alert" type="warning" showIcon
            message={t(user.pat_activation_available ? "patDeliveryNotice" :
              user.activation_available ? "deviceDeliveryNotice" : "deliveryBlocked")}
            description={t("costWarning")} />
          {page === "requests" && <><div className="section-title"><div><span className="section-index">01 / REQUEST</span><h3>{t("requestTitle")}</h3><p>{t("requestDescription")}</p></div></div>
            <div className="type-grid"><div className="type-card selected"><div className="type-top"><span>01 / COPILOT</span><Tag color="green">{t("select")}</Tag></div><strong>Copilot Sandbox</strong><p>GitHub Copilot · Azure ACA</p></div><div className="type-card inactive"><div className="type-top"><span>02 / EDITOR</span><Tag>{t("coming")}</Tag></div><strong>VS Code Sandbox</strong><p>Visual Studio Code · Azure ACA</p></div></div>
            <Alert className="auth-alert" type="info" showIcon message={t("authorizationAfterApproval")} />
            <Form form={form} layout="vertical" onFinish={async (values) => { if (await mutate("/api/v1/requests", values)) form.resetFields(); }}><Form.Item label={t("purpose")} name="purpose" rules={[{ required: true, whitespace: true, message: t("purposeRequired") }]}><Input.TextArea rows={3} maxLength={4000} placeholder={t("purposePlaceholder")} /></Form.Item><Button type="primary" htmlType="submit" loading={busy}>{t("submit")} <ArrowRightOutlined /></Button></Form></>}
          {page === "keepalive" && <KeepaliveAdmin request={apiWithTimeout} csrf={user.csrf} onAccessLost={clearAdminAccess} />}
          {page !== "keepalive" && <><div className="section-title table-heading"><div><span className="section-index">02 / {page.toUpperCase()}</span><h3>{t(page === "requests" ? "listTitle" : page)}</h3>{page === "requests" && <p>{t("listDescription")}</p>}{isResources && <p>{t("resourceDescription")}</p>}</div></div>
          {page === "resources" && <Alert className="resource-status-guide" type="info" showIcon
            message={t("resourceStatusGuideTitle")}
            description={<ul>
              <li>{t("deliveryStatusMeaning")}</li>
              <li>{t("lifecycleStatusMeaning")}</li>
              <li>{t("connectionStatusMeaning")}</li>
            </ul>} />}
          {isAdminPage && <div className="admin-query-panel">
            <Space wrap>
              <Input value={applicantInput} maxLength={255} allowClear placeholder={t("applicantLookup")}
                aria-label={t("applicantLookup")} onChange={(event) => {
                  candidateSequence.current += 1; setApplicants(null);
                  setApplicantInput(event.target.value); setApplicantOffset(0);
                  if (!event.target.value) changeAdminQuery({ owner_user_id: undefined, ownerLabel: undefined });
                }} />
              <Select allowClear placeholder={t("selectApplicant")} aria-label={t("selectApplicant")}
                style={{ minWidth: 240 }} value={adminQuery.owner_user_id}
                loading={!applicants} disabled={applicants?.status === "error"}
                options={[
                  ...(adminQuery.owner_user_id && !applicants?.rows?.some((item) => item.id === adminQuery.owner_user_id)
                    ? [{ value: adminQuery.owner_user_id, label: adminQuery.ownerLabel }] : []),
                  ...(applicants?.rows || []).map((item) => ({ value: item.id, label: `${item.login} · GitHub ${item.github_user_id}` })),
                ]}
                notFoundContent={!applicants ? t("loadingRecords") : t("noApplicants")}
                onChange={(value, option) => changeAdminQuery({ owner_user_id: value, ownerLabel: option?.label })} />
              <Button size="small" disabled={!applicants || applicants.status !== "success" || applicantOffset === 0}
                onClick={() => { candidateSequence.current += 1; setApplicants(null); setApplicantOffset(applicantOffset - PAGE_SIZE); }}>
                {t("previousApplicants")}</Button>
              <Button size="small" disabled={!applicants || applicants.status !== "success" || applicantOffset + PAGE_SIZE >= applicants.total}
                onClick={() => { candidateSequence.current += 1; setApplicants(null); setApplicantOffset(applicantOffset + PAGE_SIZE); }}>
                {t("nextApplicants")}</Button>
              {enumFields.map((field) => <Select key={field} mode="multiple" allowClear
                style={{ minWidth: 180 }} placeholder={t(filterLabels[field])} aria-label={t(filterLabels[field])}
                value={adminQuery[field] || []}
                options={[...adminOrders[field], "unknown"].map((value) => ({
                  value, label: field === "sandbox_type" ? t(`resourceTypes.${value}`) : t(`states.${value}`),
                }))}
                onChange={(value) => changeAdminQuery({ [field]: value })} />)}
              <Button onClick={clearFilters}>{t("clearFilters")}</Button>
            </Space>
            <p className="resource-operation-note">{t("applicantLookupHint")}</p>
            <p className="resource-operation-note">{t("serverSortHint")}</p>
            {page === "adminResources" && <p className="resource-operation-note">{t("createdSandboxScope")}</p>}
            {(adminQuery.resource_id || adminQuery.request_id) && <Tag closable onClose={(event) => {
              event.preventDefault(); changeAdminQuery({ resource_id: undefined, request_id: undefined });
            }}>{t(adminQuery.resource_id ? "relatedSandbox" : "relatedRequest")}: {adminQuery.resource_id || adminQuery.request_id}</Tag>}
            {!applicants && <Space role="status"><Spin size="small" />{t("loadingApplicants")}</Space>}
            {applicants?.status === "error" && <Alert type="error" showIcon message={t("applicantLookupFailed")}
              description={t(`errors.${applicants.error.code}`, { defaultValue: t("loadError") })}
              action={<Button onClick={() => setCandidateRetry((value) => value + 1)}>{t("readStatusAgain")}</Button>} />}
          </div>}
          {isAdminPage && !currentAdminResult && <Space role="status" aria-live="polite">
            <Spin />{t("loadingRecords")}</Space>}
          {isAdminPage && currentAdminResult?.status === "error" && <Alert type="error" showIcon
            message={t(currentAdminResult.rows.length ? "adminRefreshFailed" : "adminReadFailed")}
            description={t(`errors.${currentAdminResult.error.code}`, { defaultValue: t("loadError") })}
            action={<Button onClick={() => setRefreshKey((value) => value + 1)}>{t("readStatusAgain")}</Button>} />}
          {(!isAdminPage || currentAdminResult?.status === "success" || displayedRows.length > 0) &&
          <Table rowKey="id" columns={columns} dataSource={displayedRows} loading={!isAdminPage && listLoading} pagination={false}
            onChange={isAdminPage ? (_pagination, _filters, sorter) => changeAdminQuery({
              sort_by: sorter.order ? sortableFields[sorter.columnKey] : undefined,
              sort_order: sorter.order ? (sorter.order === "ascend" ? "asc" : "desc") : undefined,
            }) : undefined}
            expandable={isResources ? { expandedRowRender: resourceDetails } : undefined}
            locale={{ emptyText: isAdminPage ? <Space>{t(adminFiltered ? "noMatchingRecords" :
              page === "admin" ? "noPendingRequests" : page === "adminResources" ? "noCreatedSandboxes" : "noRequests")}
              {adminFiltered && <Button onClick={clearFilters}>{t("clearFilters")}</Button>}</Space>
              : t(page === "audit" ? "noAudit" : isResources ? "noResources" : "noRequests") }}
            scroll={{ x: true }} />}
          {isAdminPage ? <div className="list-controls">
            {currentAdminResult?.status === "success" && <span>{t("totalRecords", { count: currentAdminResult.total })} · {
              t("pageNumber", { number: Math.floor((adminQuery.offset || 0) / PAGE_SIZE) + 1 })} / {
              Math.max(1, Math.ceil(currentAdminResult.total / PAGE_SIZE))}</span>}
            <Button disabled={currentAdminResult?.status !== "success" || !adminQuery.offset}
              onClick={() => changeAdminQuery({ offset: adminQuery.offset - PAGE_SIZE })}>{t("previous")}</Button>
            <Button disabled={currentAdminResult?.status !== "success" || (adminQuery.offset || 0) + PAGE_SIZE >= currentAdminResult.total}
              onClick={() => changeAdminQuery({ offset: (adminQuery.offset || 0) + PAGE_SIZE })}>{t("next")}</Button>
          </div> : <div className="list-controls" style={{ display: "flex", gap: 12, alignItems: "center", justifyContent: "flex-end", marginTop: 16 }}><Button disabled={offset === 0 || listLoading} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>{t("previous")}</Button>
            <span>{t("pageNumber", { number: Math.floor(offset / PAGE_SIZE) + 1 })}</span>
            <Button disabled={rows.length < PAGE_SIZE || listLoading} onClick={() => setOffset(offset + PAGE_SIZE)}>{t("next")}</Button></div>}</>}
        </section></main>}
      <footer><span>SANDBOX CONTROL</span><span>GITHUB × AZURE / POC</span></footer>
      <Modal title={t("resourceDetails")} open={!!adminDetailId} footer={null} width={1000}
        onCancel={() => { detailSequence.current += 1; setAdminDetailId(null); setAdminDetail(null); }} destroyOnClose>
        {!adminDetail && <Space role="status"><Spin />{t("loadingRecords")}</Space>}
        {adminDetail?.status === "error" && <Alert type="error" showIcon message={t("adminReadFailed")}
          description={t(`errors.${adminDetail.error.code}`, { defaultValue: t("loadError") })}
          action={<Button onClick={() => setRefreshKey((value) => value + 1)}>{t("readStatusAgain")}</Button>} />}
        {adminDetail?.status === "success" && <>
          <Table rowKey="id" columns={resourceColumns} dataSource={[adminDetail.item]} pagination={false} scroll={{ x: true }} />
          {resourceDetails(adminDetail.item)}
        </>}
      </Modal>
      <Modal title={t("review")} open={!!selected} onCancel={() => {
        reviewSequence.current += 1; setSelected(null);
      }} footer={null} destroyOnClose>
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
      {user && wechatResource && <WechatBindings key={wechatResource.id} resource={wechatResource}
        csrf={user.csrf} api={apiWithTimeout} requestKeys={wechatRequestKeys.current}
        onClose={() => setWechatResource(null)} />}
      <Modal title={t("patUpdateTitle")} open={!!patRenewal} onCancel={closePatRenewal} footer={null} destroyOnClose>
        {patRenewal && <Space direction="vertical" style={{ width: "100%" }}>
          <strong>{patRenewal.environment_name}</strong>
          <AzureSandboxIdentity sandboxId={patRenewal.azure_sandbox_id} creationStatus={patRenewal.sandbox_creation_status} />
          <Alert type="warning" showIcon message={t("patUpdateNotice")} />
          <p>{t("patSameAccountDescription", { login: user?.login })} {t("patIdentityNotVerified")}</p>
          {patRenewalReadError && <Alert type="error" showIcon message={t("resourceLatestUnavailable")}
            description={t(`errors.${patRenewalReadError.code}`, { defaultValue: patRenewalReadError.message })} />}
          {!patRenewalStatus && !patRenewalReadError && <Spin />}
          {patRenewalStatus && <>
            {!patRenewalStatus.pat_update_available &&
              <Alert type="info" showIcon message={t("patUpdateUnavailable")} />}
            {resourceOperationFeedback(patRenewalStatus)}
            <p>{t("patUpdateCredentialLabel")}: <strong>{t(`patUpdateStates.${patRenewalStatus.pat_update_status}`)}</strong></p>
            <p>{t("patUpdateVerificationLabel")}: <strong>{t(`patVerificationStates.${patRenewalStatus.pat_verification_status}`)}</strong></p>
            {patRenewalStatus.pat_updated_at && <p>{t("patUpdatedAt")}: {new Date(patRenewalStatus.pat_updated_at).toLocaleString(i18n.language)}</p>}
            {patRenewalStatus.pat_verified_at && <p>{t("patVerifiedAt")}: {new Date(patRenewalStatus.pat_verified_at).toLocaleString(i18n.language)}</p>}
            {patRenewalStatus.last_error_code && <Alert type="error" showIcon message={
              resourceError(patRenewalStatus.last_error_code, t("patUpdateFailed"))
            } />}
            {patRenewalStatus.pat_verification_status === "passed" &&
              <Alert type="success" showIcon message={t("patUpdatePassed")} description={t("patUpdateCheckScope")} />}
            <Input.Password value={patRenewalInput} onChange={(event) => setPatRenewalInput(event.target.value)}
              disabled={!patRenewalStatus.can_update_pat || !!patRenewalReadError || resourceOperationBlocked(patRenewalStatus)}
              maxLength={4096} autoComplete="off" placeholder={t("patPlaceholder")} aria-label={t("patPlaceholder")}
              aria-describedby="sandbox-pat-renewal-help" />
            <p id="sandbox-pat-renewal-help">{t("patCreationHint")}{" "}
              <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener noreferrer">{t("patCreateLink")}</a>{" · "}
              <a href="https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli#authenticating-with-a-personal-access-token"
                target="_blank" rel="noopener noreferrer">{t("patDocsLink")}</a>
            </p>
            <Checkbox checked={patRenewalConfirmed} onChange={(event) => setPatRenewalConfirmed(event.target.checked)}>
              {t("sameAccountConfirm")}
            </Checkbox>
            <Button type="primary" loading={resourceFeedback[patRenewal.id]?.phase === "submitting"}
              disabled={!patRenewalStatus.can_update_pat || !!patRenewalReadError || !patRenewalConfirmed
                || !patRenewalInput.startsWith("github_pat_") || patRenewalInput.length <= "github_pat_".length
                || /\s/.test(patRenewalInput) || resourceOperationBlocked(patRenewalStatus)}
              onClick={submitPatRenewal}>{t("updatePat")}</Button>
          </>}
        </Space>}
      </Modal>
      <Modal title={t("activationTitle")} open={!!activation} onCancel={closeActivation} footer={null} destroyOnClose>
        {activation && <div className="activation-panel">
          <div className="activation-heading">
            <span className="activation-index">{user?.pat_activation_available ? "01 / COPILOT PAT" : "01 / COPILOT DEVICE LOGIN"}</span>
            <strong>{activation.environment_name}</strong>
          </div>
          <Alert type="warning" showIcon message={t("sameAccountTitle")}
            description={t(user?.pat_activation_available ? "patSameAccountDescription" : "sameAccountDescription", { login: user?.login })} />
          {user?.pat_activation_available && <p className="activation-note">{t("patPresetLimits")}</p>}
          <p className="activation-note">{t(user?.pat_activation_available ? "patIdentityNotVerified" : "identityNotVerifiedDescription")}</p>
          <div className="activation-progress">
            <strong>{t("activationProgressLabel")}</strong>
            {activationOperationFeedback(activation)}
            {!activationStatus && !activationError && !activationReadUnavailable &&
              <Space role="status" aria-live="polite"><Spin size="small" />{t("readingActivationStatus")}</Space>}
          </div>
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
              {user?.pat_activation_available && !activationStatus.pat_credential_reusable && <>
                <Input.Password value={pat} onChange={(event) => setPat(event.target.value)}
                  autoComplete="off" placeholder={t("patPlaceholder")} aria-label={t("patPlaceholder")}
                  aria-describedby="sandbox-pat-help" />
                <p id="sandbox-pat-help" className="activation-note">
                  {t("patCreationHint")}{" "}
                  <a href="https://github.com/settings/personal-access-tokens/new"
                    target="_blank" rel="noopener noreferrer">{t("patCreateLink")}</a>{" · "}
                  <a href="https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli#authenticating-with-a-personal-access-token"
                    target="_blank" rel="noopener noreferrer">{t("patDocsLink")}</a>
                </p>
              </>}
              {user?.pat_activation_available && activationStatus.pat_credential_reusable &&
                <p className="activation-note">{t("patCredentialReuse")}</p>}
              <Checkbox checked={activationConfirmed} onChange={(event) => setActivationConfirmed(event.target.checked)}>
                {t("sameAccountConfirm")}
              </Checkbox>
              <Button type="primary" loading={busy}
                disabled={!activationConfirmed || !(user?.activation_available || user?.pat_activation_available)
                  || resourceOperationBlocked(activation)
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
