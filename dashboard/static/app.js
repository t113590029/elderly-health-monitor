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
  if (r.status === 403) throw new Error("沒有權限");
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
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

async function loadVitals() {
  if (!selected) return;
  const rows = await api("GET", `/api/devices/${encodeURIComponent(selected)}/vitals`);
  $("vitals").innerHTML = rows.slice(0, 20).map(v => `<tr>
      <td>${fmtTime(v.received_at)}</td>
      <td class="${v.heart_rate > 120 || v.heart_rate < 50 ? "alert" : ""}">${esc(v.heart_rate)}</td>
      <td class="${v.fall ? "alert" : ""}">${v.fall ? "是" : "否"}</td>
      <td>${v.motion ? "有" : "無"}</td>
    </tr>`).join("") || '<tr><td colspan="4">無資料</td></tr>';
}

async function selectDevice(id) {
  selected = id;
  $("vitals-device").textContent = `– ${id}`;
  $("perm-device").textContent = `– ${id}`;
  document.querySelectorAll("#devices tr").forEach(tr =>
    tr.classList.toggle("selected", tr.dataset.id === id));
  try {
    await loadVitals();
    if (me.role === "family") await loadPermissions();
  } catch (e) { showError(e); }
}

// ---------- permissions (family) ----------

async function loadPermissions() {
  if (!selected) return;
  $("perm-section").hidden = false;
  const perms = await api("GET", `/api/devices/${encodeURIComponent(selected)}/permissions`);
  $("perms").innerHTML = perms.map(p => `<tr>
      <td>${esc(p.user_id)}</td><td>${esc(p.username)}</td>
      <td>${esc(ROLE_NAMES[p.role] || p.role)}</td><td>${fmtTime(p.granted_at)}</td>
      <td><button type="button" data-revoke="${esc(p.user_id)}">移除</button></td>
    </tr>`).join("") || '<tr><td colspan="5">尚未授權其他人</td></tr>';
  $("perms").querySelectorAll("button[data-revoke]").forEach(b =>
    b.addEventListener("click", () => changePermission("DELETE", b.dataset.revoke)));
}

async function changePermission(method, userId) {
  const verb = method === "PUT" ? "授權給" : "移除";
  if (!confirm(`確定要${verb}使用者 ${userId} 查看 ${selected}？`)) return;
  try {
    await api(method, `/api/devices/${encodeURIComponent(selected)}/permissions/${encodeURIComponent(userId)}`);
    await loadPermissions();
  } catch (e) { showError(e); }
}

$("grant-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const id = $("grant-user").value;
  if (/^[1-9][0-9]*$/.test(id)) changePermission("PUT", id);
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

$("logout").addEventListener("click", async () => {
  try {
    await fetch("/api/logout", { method: "POST", credentials: "same-origin" });
  } finally {
    location.replace("/login");
  }
});

// ---------- start ----------

async function refresh() {
  try {
    await loadDevices();
    await loadVitals();
    $("error").hidden = true;
    $("updated").textContent = `更新於 ${new Date().toLocaleTimeString()}`;
  } catch (e) { showError(e); }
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
