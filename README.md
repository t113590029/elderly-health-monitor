# 獨居長者安全物聯網健康監測系統

物聯網安全技術 期末專題 — 第四組

穿戴式裝置（模擬器）回傳心率、跌倒與活動資料，後端偵測異常後以 Telegram 通知家屬，家屬可透過 HTTPS 網頁查看。本專題的重點是**每一層的資訊安全**：裝置身分、通訊加密、憑證撤銷、帳號與權限、網頁安全與系統層 DoS 防護。

## 系統架構

```
智慧手錶（device/simulator.py）
   │  MQTT over TLS（8883，雙向憑證）
   ▼
Mosquitto broker（broker/）── ACL：每台裝置只能寫自己的 topic
   │  MQTT over TLS（backend 憑證）
   ▼
後端 Flask + SQLite（backend/）── 異常偵測 → Telegram 警報
   │  /api
   ▼
nginx HTTPS（deploy/nginx/）→ 網頁儀表板（dashboard/）→ 家屬／醫師
```

部署環境：Ubuntu VM（mosquitto 2.0、Flask、nginx、kernel module `mqtt_synlimit`）。

## 資安設計

| 層級 | 威脅 | 防禦 | 位置 |
| --- | --- | --- | --- |
| 通訊 | 竊聽（CWE-319） | TLS 1.2+，VM 上只開 8883 | `broker/mosquitto.vm.conf` |
| 裝置 | 冒充（CWE-306） | 自建 CA、雙向 TLS、`use_identity_as_username`、ACL `pattern %u` | `certs/`、`broker/acl` |
| 裝置 | 遺失（CWE-299） | CRL 憑證撤銷（`crlfile`） | `broker/README.md` |
| 服務 | DoS（CWE-400） | `max_packet_size 1024`、禁止匿名、kernel SYN 限流 | `broker/`、`kernel/` |
| 帳號 | 暴力破解（CWE-307） | bcrypt、5 次失敗鎖定 15 分鐘、nginx `/api/login` 限流 429 | `backend/`、`deploy/nginx/` |
| 資料 | 越權存取（CWE-639） | RBAC（family／doctor／caregiver）、裝置綁定 | `backend/` |
| 網頁 | XSS／點擊劫持（CWE-79） | CSP、輸出跳脫、X-Frame-Options、HSTS | `dashboard/`、`deploy/nginx/` |
| 警報 | 資料外洩 | 訊息不含生理數值，只提示登入查看 | `backend/alert.py` |

## 目錄結構

| 資料夾 | 內容 |
| --- | --- |
| `backend/` | Flask API、MQTT client、SQLite、登入與 RBAC、Telegram 警報 |
| `broker/` | Mosquitto 設定（本機／VM）、ACL、CRL 說明 |
| `certs/` | CA 與憑證申請流程、擴充設定檔（私鑰與憑證不進 Git） |
| `dashboard/` | 網頁儀表板與登入頁 |
| `deploy/nginx/` | nginx HTTPS 與安全 Header 設定 |
| `device/` | 穿戴式裝置模擬器 |
| `kernel/` | Netfilter 核心模組 `mqtt_synlimit`（SYN 限流） |
| `tests/` | 警報與後端回歸測試、SYN flood 測試腳本 |
| `docs/` | 報告與截圖 |

每個資料夾都有自己的 `README.md`，詳細步驟請見各資料夾。

## 快速開始（本機）

前置：Python 3、mosquitto 2.x、由小組 CA 簽發的憑證放在 `certs/`（見 `certs/README.md`）。

```bash
# 1. broker
mosquitto -c broker/mosquitto.conf -v

# 2. 後端（另開終端機；環境變數見 backend/README.md）
pip install -r backend/requirements.txt
python backend/app.py

# 3. 模擬裝置（另開終端機）
python device/simulator.py --device dev01 --interval 2

# 4. 儀表板（本機開發，HTTP）
python dashboard/dev_server.py   # http://127.0.0.1:8000
```

VM 部署（只開 8883、nginx HTTPS、kernel module）請見 `broker/README.md`、`dashboard/README.md`、`kernel/README.md`。

## 測試結果

| 測試 | 結果 |
| --- | --- |
| `tests/test_alert.py` | 20/20 通過 |
| `tests/test_backend_m3.py` | 36/36 通過 |
| dev01 冒充寫入 dev02 topic | broker 拒絕（Denied PUBLISH） |
| 撤銷 dev03 憑證後連線 | TLS 握手失敗（certificate verify failed） |
| SYN flood 50 個連線 | 未載入模組 50/50 進入；載入後 10 通過、40 丟棄 |
| 整合測試 | 心率過高、跌倒、離線三種 Telegram 警報皆正常送達 |

## 已知限制

- 警報發送失敗不會主動重試（會釋放冷卻時間）
- kernel module 擋不住分散式 SYN flood，使用固定時間窗，只保護 LOCAL_IN
- 自建 CA 需在瀏覽器手動信任
- CRL 需更新後重新載入 broker 才生效

## 安全注意事項

私鑰（`*.key`）、憑證、CRL、`.env`、資料庫皆由 `.gitignore` 排除，不會上傳。Telegram Bot token 只放在本機 `.env`。

## 組員與分工

| 組員 | 負責項目 | 貢獻度 |
| --- | --- | --- |
| 鄧玉璿 | CA／PKI、MQTT 安全（mTLS、ACL、CRL）、警報與 Telegram、整合測試 | 33.3% |
| 李冠成 | 後端 Flask、登入鎖定、Session、RBAC、資料庫、存取紀錄、Telegram 綁定 | 33.3% |
| 阿木樂 | nginx HTTPS、安全 Header、Dashboard、Kernel module、VM 部署 | 33.3% |
