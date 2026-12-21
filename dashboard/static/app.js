// Dashboard. All data comes from the backend API; the backend does every
// permission check. The page only hides sections a role can't use.
//   GET    /api/me
//   GET    /api/devices                                   family, doctor
//   GET    /api/devices/<id>/vitals                       family, doctor
//   GET    /api/devices/<id>/permissions                  family
//   PUT    /api/devices/<id>/permissions/<user_id>        family
//   DELETE /api/devices/<id>/permissions/<user_id>        family
//   POST   /api/telegram/bind/code                        family, caregiver
//   DELETE /api/telegram/bind                             family, caregiver
//   POST   /api/logout
const STALE_SECONDS = 30;   // no data for 30 s -> show as offline
const REFRESH_MS = 5000;
const ROLE_NAMES = { family: "家屬", doctor: "醫師", caregiver: "照護者" };

let me = null;
let selected = null;

const $ = (id) => document.getElementById(id);

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function fmtTime(ts) {
  const d = new Date(ts);
  return isNaN(d) ? esc(ts) : esc(d.toLocaleString());
}

function age(ts) {
  return (Date.now() - new Date(ts).getTime()) / 1000;
}

async function api(method, url, body) {
  const opts = { method, credentials: "same-origin", headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(url, opts);
  if (r.status === 401) {
    location.replace("/login");
    throw new Error("請重新登入");
  }
  if (!r.ok) {
    const e = new Error(r.status === 403 ? "沒有權限" : `HTTP ${r.status}`);
    e.status = r.status;
    throw e;
  }
  // Some responses (e.g. DELETE) may have no body (HTTP 204): don't crash on them.
  if (r.status === 204) return null;
  const text = await r.text();
  return text ? JSON.parse(text) : null;
}

function showError(e) {
  $("error").textContent = `錯誤：${e.message}`;
  $("error").hidden = false;
}

// ---------- devices + vitals ----------

async function loadDevices() {
  const devices = await api("GET", "/api/devices");
  const body = $("devices");
  if (!devices.length) { body.innerHTML = '<tr><td colspan="3">沒有可查看的裝置</td></tr>'; return; }
  body.innerHTML = devices.map(d => {
    const stale = age(d.last_seen) > STALE_SECONDS;
    return `<tr data-id="${esc(d.device_id)}" class="${d.device_id === selected ? "selected" : ""}">
      <td>${esc(d.device_id)}</td>
      <td>${fmtTime(d.last_seen)}</td>
      <td class="${stale ? "stale" : "ok"}">${stale ? "離線 / 無回應" : "正常"}</td>
    </tr>`;
  }).join("");
  body.querySelectorAll("tr").forEach(tr =>
    tr.addEventListener("click", () => selectDevice(tr.dataset.id)));
}

// Every load is for one device. If the user clicked another device while the
// request was in flight, the answer is stale: throw it away instead of showing
// device A's data (or permission buttons) under device B's name.
async function loadVitals(device) {
  if (!device) return;
  const rows = await api("GET", `/api/devices/${encodeURIComponent(device)}/vitals`);
  if (device !== selected) return;
  $("vitals").innerHTML = rows.slice(0, 20).map(v => `<tr>
      <td>${fmtTime(v.received_at)}</td>
      <td class="${v.heart_rate > 120 || v.heart_rate < 50 ? "alert" : ""}">${esc(v.heart_rate)}</td>
      <td class="${v.fall ? "alert" : ""}">${v.fall ? "是" : "否"}</td>
      <td>${v.motion ? "有" : "無"}</td>
    </tr>`).join("") || '<tr><td colspan="4">無資料</td></tr>';
}

// Remove health data / permission rows from the screen (e.g. access was revoked).
function clearDeviceDetails(message) {
  $("vitals").innerHTML = `<tr><td colspan="4">${esc(message)}</td></tr>`;
  $("perms").innerHTML = "";
  $("perm-section").hidden = true;
}

async function selectDevice(id) {
  selected = id;
  $("vitals-device").textContent = `– ${id}`;
  $("perm-device").textContent = `– ${id}`;
  document.querySelectorAll("#devices tr").forEach(tr =>
    tr.classList.toggle("selected", tr.dataset.id === id));
  clearDeviceDetails("載入中…");
  try {
    await loadVitals(id);
    if (me.role === "family") await loadPermissions(id);
  } catch (e) { handleDeviceError(id, e); }
}

function handleDeviceError(device, e) {
  if (device !== selected) return;            // error from an old request
  if (e.status === 403) clearDeviceDetails("沒有權限查看此裝置");
  showError(e);
}

// ---------- permissions (family) ----------

async function loadPermissions(device) {
  if (!device) return;
  const perms = await api("GET", `/api/devices/${encodeURIComponent(device)}/permissions`);
  if (device !== selected) return;
  $("perm-section").hidden = false;
  $("perms").innerHTML = perms.map(p => `<tr>
      <td>${esc(p.user_id)}</td><td>${esc(p.username)}</td>
      <td>${esc(ROLE_NAMES[p.role] || p.role)}</td><td>${fmtTime(p.granted_at)}</td>
      <td><button type="button" data-device="${esc(device)}" data-revoke="${esc(p.user_id)}">移除</button></td>
    </tr>`).join("") || '<tr><td colspan="5">尚未授權其他人</td></tr>';
  $("perms").querySelectorAll("button[data-revoke]").forEach(b =>
    b.addEventListener("click", () => changePermission("DELETE", b.dataset.device, b.dataset.revoke)));
}

// `device` is fixed when the button/form is used, never read from `selected`
// later, so a click can't apply to a different device than the one shown.
async function changePermission(method, device, userId) {
  const verb = method === "PUT" ? "授權給" : "移除";
  if (!confirm(`確定要${verb}使用者 ${userId} 查看 ${device}？`)) return;
  try {
    await api(method, `/api/devices/${encodeURIComponent(device)}/permissions/${encodeURIComponent(userId)}`);
    if (device === selected) await loadPermissions(device);
  } catch (e) { handleDeviceError(device, e); }
}

$("grant-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const id = $("grant-user").value;
  if (selected && /^[1-9][0-9]*$/.test(id)) changePermission("PUT", selected, id);
});

// ---------- Telegram (family, caregiver) ----------

$("bind-code").addEventListener("click", async () => {
  try {
    const r = await api("POST", "/api/telegram/bind/code", {});
    $("bind-result").innerHTML =
      `綁定碼：<code>${esc(r.code)}</code>（${Math.round(r.expires_in / 60)} 分鐘內有效，只能用一次）`;
    $("bind-result").hidden = false;
  } catch (e) { showError(e); }
});

$("unbind").addEventListener("click", async () => {
  if (!confirm("確定要解除 Telegram 綁定？解除後不會再收到警報。")) return;
  try {
    await api("DELETE", "/api/telegram/bind");
    $("bind-result").textContent = "已解除綁定";
    $("bind-result").hidden = false;
  } catch (e) { showError(e); }
});

// ---------- logout ----------

// Only leave the page once the server confirms the session is gone; otherwise
// the user would think they logged out while the session is still valid.
$("logout").addEventListener("click", async () => {
  try {
    const r = await fetch("/api/logout", { method: "POST", credentials: "same-origin" });
    if (!r.ok) throw new Error(`登出失敗（HTTP ${r.status}），請再試一次`);
    location.replace("/login");
  } catch (e) { showError(e); }
});

// ---------- start ----------

async function refresh() {
  const device = selected;
  try {
    await loadDevices();
    await loadVitals(device);
    $("error").hidden = true;
    $("updated").textContent = `更新於 ${new Date().toLocaleTimeString()}`;
  } catch (e) { handleDeviceError(device, e); }
}

async function start() {
  try {
    me = await api("GET", "/api/me");
  } catch (e) { return; }  // 401 already redirected to /login
  $("whoami").textContent = `${me.username}（${ROLE_NAMES[me.role] || me.role}）`;

  const canSeeData = me.role === "family" || me.role === "doctor";
  $("devices-section").hidden = !canSeeData;
  $("vitals-section").hidden = !canSeeData;
  $("caregiver-section").hidden = me.role !== "caregiver";
  $("telegram-section").hidden = !(me.role === "family" || me.role === "caregiver");

  if (canSeeData) {
    await refresh();
    setInterval(refresh, REFRESH_MS);
  }
}

start();
