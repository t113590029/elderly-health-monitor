# dashboard – 網頁儀表板（HTTPS、登入、角色存取控制）

負責：Eddie。網頁只透過後端 API 取資料，**所有權限檢查都在後端做**，網頁只是把該角色用不到的區塊隱藏。

## 頁面

| 頁面 | 內容 |
|---|---|
| `/login` | 登入（`POST /api/login`）。錯誤訊息一律「帳號或密碼錯誤」，不透露帳號是否存在或被鎖定 |
| `/` | 目前使用者＋登出；依角色顯示： |
| 　家屬 family | 可查看的裝置＋last_seen（超過 30 秒顯示「離線」）、最近紀錄、**授權管理**（新增／移除醫師或照護者）、Telegram 綁定 |
| 　醫師 doctor | 被授權的裝置＋最近紀錄 |
| 　照護者 caregiver | 不能看健康資料，只有 Telegram 綁定 |

未登入（API 回 401）→ 自動導向 `/login`。

## 安全設計（報告用）

- Session cookie 由後端設定為 `HttpOnly`、`Secure`、`SameSite=Lax`；網頁 JS 讀不到。
- 網頁與 API 同源（nginx 把 `/api/` 轉給 Flask），不需要 CORS。
- 所有從 API 來的字串都經過 HTML escape、網址參數用 `encodeURIComponent`，避免 XSS。
- nginx 加上 CSP（只允許同源 script，不允許 inline script）、HSTS、`X-Frame-Options: DENY`、`nosniff`。
- 只開 TLS 1.2／1.3；HTTP 80 一律轉到 HTTPS。

## 本機開發（不用 HTTPS）

```bash
# 終端機 1：後端（照 backend/README.md），加上 FLASK_COOKIE_SECURE=0
# 終端機 2：
pip install flask
python dashboard/dev_server.py      # http://127.0.0.1:8000 ，/api 會轉給 127.0.0.1:5000
```

已用冠成的 M3 後端（PR #8）測試：登入／錯誤密碼、家屬看裝置＋紀錄＋授權醫師＋取得 Telegram 綁定碼、
醫師只看到被授權的裝置（其他裝置 403）、照護者看不到資料（403）、登出後 401。

## 在 VM 上啟用 HTTPS（M3／M4）

### 1. 產生網站私鑰與 CSR（在 VM 上，key 不離開 VM）

```bash
cd ~/elderly-health-monitor/certs
chmod 700 .                       # certs 資料夾只有自己能進入
(umask 077 && openssl genrsa -out web.key 2048)   # 私鑰一產生就是 600，其他使用者不能讀
chmod 600 web.key                 # 已經產生過的 web.key 也要補上
ls -l web.key                     # 應顯示 -rw-------
openssl req -new -key web.key -subj "/C=TW/O=Group4 IoT/CN=elderly.local" -out web.csr
hostname -I        # 記下 VM 的 IP
```

**只把 `web.csr` 和 VM 的 IP 傳給玉璿**。玉璿用 `certs/web.ext`（把 `VM_IP_HERE` 換成 VM 的 IP）簽發：

```bash
openssl x509 -req -in web.csr -CA ca.crt -CAkey ca.key -CAserial ca.srl \
  -days 365 -sha256 -extfile web.ext -out web.crt
```

收回 `web.crt` 放進 `certs/`。

### 2. 安裝 nginx

```bash
sudo apt install -y nginx
sudo mkdir -p /etc/nginx/certs
sudo cp certs/web.crt /etc/nginx/certs/web.crt
sudo cp certs/web.key /etc/nginx/certs/web.key
sudo chown root:root /etc/nginx/certs/web.key
sudo chmod 600 /etc/nginx/certs/web.key
sudo cp deploy/nginx/elderly-health.conf /etc/nginx/sites-available/elderly-health
sudo ln -sf /etc/nginx/sites-available/elderly-health /etc/nginx/sites-enabled/elderly-health
sudo rm -f /etc/nginx/sites-enabled/default
chmod o+x ~ ~/elderly-health-monitor ~/elderly-health-monitor/dashboard   # 讓 nginx 讀得到靜態檔
# o+x 只開放「穿過」資料夾，不能列出內容；certs/ 是 700、web.key 是 600，其他使用者仍讀不到私鑰
ls -ld certs && ls -l certs/web.key   # 應為 drwx------ 與 -rw-------
sudo nginx -t && sudo systemctl reload nginx
```

### 3. 測試

```bash
curl --cacert certs/ca.crt https://localhost/login -o /dev/null -w "%{http_code}\n"   # 200
curl -I http://localhost                                                              # 301 → https
```

Demo 電腦：安裝 `ca.crt` 為受信任的根憑證，並在 hosts 檔加 `<VM IP> elderly.local`，
瀏覽器開 `https://elderly.local` 不會出現「不安全」。
