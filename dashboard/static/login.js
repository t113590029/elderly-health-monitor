// Login page: POST /api/login (JSON). The backend sets an HttpOnly session cookie.
// Error message is always the same, so the page doesn't reveal whether
// the username exists or the account is locked (backend does the same).
const form = document.getElementById("login-form");
const err = document.getElementById("error");
const btn = document.getElementById("submit");

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  err.hidden = true;
  btn.disabled = true;
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: document.getElementById("username").value.trim(),
        password: document.getElementById("password").value,
      }),
    });
    if (r.ok) {
      location.replace("/");
      return;
    }
    err.textContent = r.status === 429 ? "嘗試次數過多，請稍後再試" : "帳號或密碼錯誤";
  } catch (_) {
    err.textContent = "無法連線到伺服器";
  }
  document.getElementById("password").value = "";
  err.hidden = false;
  btn.disabled = false;
});
