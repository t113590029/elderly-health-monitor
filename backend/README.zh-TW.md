
# 獨居長者安全物聯網健康監測系統 — 後端

[English](README.md) | 繁體中文

## 系統概述

本後端負責 MQTT 健康資料接收、SQLite 資料儲存、使用者身分驗證、角色存取控制、監控儀表板 API、存取日誌，以及安全的 Telegram 帳號綁定與警報接收者管理。

## 已實作功能

### M1：後端原型

- Flask HTTP 伺服器
- paho-mqtt MQTT Client
- SQLite 資料庫
- 健康資料（vitals）接收與儲存
- 裝置心跳（heartbeat）處理
- 使用伺服器 UTC 時間記錄 last_seen
- JSON 資料格式驗證
- 裝置 ID 一致性驗證
- 參數化 SQL 查詢
- MQTT 自動重新連線

### M2：安全性與 API 開發

- MQTT 雙向 TLS（mTLS）客戶端設定
- CA 憑證及客戶端憑證載入
- TLS 伺服器身分驗證
- 裝置 ID 格式與長度限制
- MQTT 訊息例外處理
- bcrypt 密碼雜湊與驗證
- Session 使用者身分驗證
- 共用登入驗證裝飾器
- 受身分驗證保護的 Dashboard API
- Token 保護的警報接收者 API
- SQLite 資料庫結構遷移

### M3：安全功能強化

- 連續登入失敗五次後鎖定帳號
- 帳號鎖定 15 分鐘後自動解除
- 伺服器端 Session 管理與撤銷
- Session 有效期限 30 分鐘
- bcrypt 登入時間差防護
- 最低密碼長度限制
- RBAC 角色存取控制
- 裝置層級存取權限
- 家屬授權與撤銷管理
- 依裝置篩選 Telegram 警報接收者
- API 自動存取日誌
- Telegram 帳號控制權驗證
- 五分鐘有效的一次性綁定碼
- 帳號與裝置初始化 CLI 工具

## 開發環境

- Python 3.12
- Mosquitto MQTT Broker
- Flask
- paho-mqtt
- bcrypt
- SQLite（Python 內建）

## 安裝方式

請先進入 backend 資料夾。

### 1. 建立 Python 虛擬環境

```bash
python -m venv .venv
```

### 2. 啟用虛擬環境

Windows PowerShell：

```powershell
.\.venv\Scripts\Activate.ps1
```

Linux / macOS：

```bash
source .venv/bin/activate
```

### 3. 安裝依賴套件

```bash
python -m pip install -r requirements.txt
```

## 系統設定

### 環境變數

| 環境變數 | 預設值 | 說明 |
|---|---|---|
| MQTT_HOST | 127.0.0.1 | MQTT Broker 位址 |
| MQTT_PORT | 8883 | MQTT Broker 連接埠 |
| FLASK_SECRET_KEY | 必須設定 | Session 簽署金鑰 |
| FLASK_COOKIE_SECURE | 1 | 是否要求 HTTPS Cookie |
| ALERT_API_TOKEN | 未設定 | 警報接收者服務驗證 Token |
| TELEGRAM_BIND_API_TOKEN | 未設定 | Telegram 綁定服務驗證 Token |

產生 Secret Key：

```powershell
$env:FLASK_SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
```

僅供本機 HTTP 測試：

```powershell
$env:FLASK_COOKIE_SECURE = "0"
```

產生兩組獨立服務 Token：

```powershell
$env:ALERT_API_TOKEN = python -c "import secrets; print(secrets.token_hex(32))"

$env:TELEGRAM_BIND_API_TOKEN = python -c "import secrets; print(secrets.token_hex(32))"
```

兩組服務 Token 必須不同，並透過安全方式與對應服務的管理者共享。

Secret Key 與服務 Token 不得提交至 Git。

### MQTT 雙向 TLS

後端預設使用 Port 8883。

所需憑證檔案：

```text
certs/
├── ca.crt
├── backend.crt
└── backend.key
```

憑證路徑以專案目錄為基準，不受程式執行目錄影響。

後端會驗證 Broker 憑證及主機身分，並提供客戶端憑證進行雙向 TLS 身分驗證。

Port 1883 僅保留供過渡期間本機測試：

```powershell
$env:MQTT_PORT = "1883"
```

TLS 連線失敗時不會自動降級為未加密 MQTT。

完成 mTLS 整合測試後，正式部署應移除未加密 MQTT 存取。

私鑰不得提交至 Git。

## 執行方式

完成環境變數設定並啟動 MQTT Broker 後，於 backend 資料夾執行：

```bash
python app.py
```

Flask 本機伺服器位址：

```text
http://127.0.0.1:5000
```

Flask 開發伺服器僅供本機測試。

正式部署必須使用 HTTPS、適當的 WSGI 伺服器及存取權限控制。

## MQTT Topic

後端訂閱以下 Topic：

- `elder/+/vitals`
- `elder/+/heartbeat`

### 健康資料格式（Vitals）

```json
{
    "device_id": "device01",
    "timestamp": "2026-12-08T20:00:00+08:00",
    "heart_rate": 80,
    "fall": false,
    "motion": true
}
```

### 心跳訊息格式（Heartbeat）

```json
{
    "device_id": "device01"
}
```

裝置 ID 長度限制為 1 至 32 個字元，僅允許英文字母、數字、底線及連字號。

JSON 中的裝置 ID 必須與 MQTT Topic 一致。

後端會忽略收到時具有 retain 標記的 MQTT 訊息。

## SQLite 資料庫

後端啟動時會自動初始化 SQLite 資料庫。

### 資料表

| 資料表 | 說明 |
|---|---|
| devices | 裝置 ID 與最後上線時間 |
| vitals | 裝置健康監測紀錄 |
| users | 使用者帳號與身分驗證資訊 |
| sessions | 伺服器端 Session 紀錄 |
| device_permissions | 使用者與裝置權限關聯 |
| access_logs | API 存取與安全事件紀錄 |
| telegram_bind_codes | 一次性 Telegram 綁定碼雜湊 |

### users 資料表

| 欄位 | 型態 | 說明 |
|---|---|---|
| id | INTEGER | 使用者主鍵 |
| username | TEXT | 唯一登入帳號 |
| password_hash | TEXT | bcrypt 密碼雜湊 |
| role | TEXT | 使用者角色 |
| created_at | TEXT | 帳號建立時間 |
| telegram_chat_id | TEXT | Telegram Chat ID |
| telegram_verified_at | TEXT | Telegram 綁定驗證時間 |
| failed_attempts | INTEGER | 連續登入失敗次數 |
| locked_until | TEXT | 帳號鎖定到期時間 |

既有資料庫會在初始化過程中自動進行結構遷移，不需刪除原有資料。

last_seen 與 received_at 均使用伺服器 UTC 時間，而不是裝置自行提供的 timestamp。

使用者密碼以 bcrypt 雜湊值儲存，不儲存明文密碼。

## 身分驗證與 Session 安全

### 密碼規則

- 新建立的密碼至少需要 8 個字元。
- bcrypt 輸入長度不得超過 72 Bytes。
- bcrypt 成本參數為 12。
- 支援符合長度限制的中文及其他 Unicode 字元。

既有短密碼仍可進行驗證，但正式部署前應更換弱密碼。

### 登入鎖定

使用者連續輸入五次錯誤密碼後，帳號會暫時鎖定。

- 鎖定時間為 15 分鐘。
- 登入成功後重設失敗次數。
- 鎖定期間再次嘗試登入不會延長原鎖定時間。
- 鎖定到期後可以再次進行登入驗證。

登入失敗會回傳通用錯誤訊息，避免直接暴露帳號是否存在。

### 登入時間差防護

當帳號不存在或已被鎖定時，後端仍會使用 Dummy Password Hash 執行 bcrypt 比對。

此機制可降低透過回應時間推測帳號是否存在的風險，但無法保證所有請求的執行時間完全一致。

### Session 管理

Session 使用隨機產生的 Session ID，並在 SQLite 中儲存有效期限及使用者關聯。

- 固定有效期限為 30 分鐘。
- 受保護的 API 均會檢查 Session 有效性。
- 到期或撤銷的 Session 將被拒絕。
- 登出時刪除伺服器端 Session 紀錄。
- 重新登入時撤銷目前瀏覽器先前的 Session。

Session Cookie 使用 HttpOnly 與 SameSite=Lax，並預設啟用 Secure Cookie。

## RBAC 角色存取控制

系統正式定義三種使用者角色：

| 權限 | 家屬 family | 醫師 doctor | 照護人員 caregiver |
|---|:---:|:---:|:---:|
| 登入及登出 | 允許 | 允許 | 允許 |
| 查看授權裝置 | 允許 | 允許 | 禁止 |
| 查看授權健康資料 | 允許 | 允許 | 禁止 |
| 管理所屬裝置權限 | 允許 | 禁止 | 禁止 |
| 接收授權裝置警報 | 允許 | 禁止 | 允許 |
| 查看其他家庭資料 | 禁止 | 禁止 | 禁止 |

### 裝置層級權限

裝置權限儲存在 device_permissions 關聯表中。

- 家屬只能管理自己被分配的裝置。
- 醫師只能查看取得授權的裝置資料。
- 照護人員只能接收指定裝置的警報，不能查看健康資料。
- 初始家屬裝置關聯由可信任的主機管理流程建立。
- 家屬可授權或撤銷醫師及照護人員的裝置權限。
- 權限撤銷後，即使使用者仍持有有效 Session，也無法於後續請求繼續讀取該裝置資料。

新建立的帳號只允許 family、doctor 和 caregiver 三種角色。

原本 M2 使用的 admin 測試帳號應在正式展示前改用符合角色規則的帳號。

## 帳號與裝置初始化工具

manage_users.py 提供主機管理者使用的命令列工具。

以下指令於專案根目錄執行。

### 建立帳號

```bash
python backend/manage_users.py create-user --username family01 --role family

python backend/manage_users.py create-user --username doctor01 --role doctor

python backend/manage_users.py create-user --username caregiver01 --role caregiver
```

程式會要求互動式輸入並確認密碼，避免將密碼直接寫在指令中。

### 分配裝置

```bash
python backend/manage_users.py assign-device --username family01 --device-id dev01
```

必須先確認裝置已存在於資料庫中。

只有 family 角色能透過此工具建立初始裝置管理關係。

此工具僅供可信任的主機管理者使用，不提供公開的 HTTP API。

## HTTP API

| Method | Endpoint | 權限要求 |
|---|---|---|
| GET | / | 公開 |
| GET | /api/health | 公開 |
| POST | /api/login | 帳號與密碼 |
| POST | /api/logout | 清除及撤銷 Session |
| GET | /api/me | 有效 Session |
| GET | /api/devices | 家屬、醫師 |
| GET | /api/devices/{device_id}/vitals | 獲授權的家屬、醫師 |
| GET | /api/devices/{device_id}/permissions | 所屬家屬 |
| PUT | /api/devices/{device_id}/permissions/{user_id} | 所屬家屬 |
| DELETE | /api/devices/{device_id}/permissions/{user_id} | 所屬家屬 |
| GET | /api/alert/recipients?device_id={device_id} | 警報服務 Token |
| POST | /api/telegram/bind/code | 家屬、照護人員 |
| POST | /api/telegram/bind/confirm | Telegram 綁定服務 Token |
| DELETE | /api/telegram/bind | 家屬、照護人員 |

### 使用者登入

`POST /api/login`

請求範例：

```json
{
    "username": "family01",
    "password": "ExamplePassword"
}
```

驗證成功時回傳 HTTP 200 並建立 Session。

帳號密碼錯誤或帳號仍在鎖定期間時回傳 HTTP 401。

無效請求格式回傳 HTTP 400。

### Dashboard API

`GET /api/devices`

回傳目前使用者獲得授權的裝置清單。

`GET /api/devices/{device_id}/vitals`

回傳指定授權裝置最近 100 筆健康資料。

若已獲授權但沒有健康紀錄，則回傳空陣列。

未登入時回傳 HTTP 401。

角色不符、裝置未授權或裝置不存在時，適用的端點會回傳 HTTP 403。

成功回應包含 `Cache-Control: no-store`。

### 家屬權限管理 API

查看授權名單：

```text
GET /api/devices/dev01/permissions
```

授權使用者 ID 3：

```text
PUT /api/devices/dev01/permissions/3
```

撤銷使用者 ID 3 的權限：

```text
DELETE /api/devices/dev01/permissions/3
```

只有被分配為該裝置管理者的家屬能執行此類操作。

授權名單不包含密碼雜湊及 Telegram Chat ID。

## 警報接收者 API

```text
GET /api/alert/recipients?device_id=dev01
```

必要的 HTTP Header：

```text
Authorization: Bearer <ALERT_API_TOKEN>
```

回應範例：

```json
[
    {
        "id": 1,
        "username": "family01",
        "role": "family",
        "telegram_chat_id": "123456789"
    }
]
```

警報接收者必須同時符合以下四項條件：

1. 具有指定裝置的授權。
2. 使用者角色為家屬或照護人員。
3. 已設定非空白 Telegram Chat ID。
4. 已完成 Telegram 綁定驗證。

| 情況 | HTTP 狀態碼 |
|---|---|
| 合法請求 | 200 |
| 缺少或錯誤 Token | 401 |
| 缺少、重複或無效裝置 ID | 400 |
| 尚未設定服務 Token | 503 |

回應包含 `Cache-Control: no-store`。

使用者登入的 Session 無法代替服務 Token 存取此 API。

## Telegram 帳號綁定驗證

此功能透過可信任的 Telegram Bot 服務驗證使用者是否能控制所綁定的 Telegram 帳號。

### 1. 申請綁定碼

```text
POST /api/telegram/bind/code
Content-Type: application/json
```

請求內容：

```json
{}
```

回應範例：

```json
{
    "code": "<32字元驗證碼>",
    "expires_in": 300
}
```

### 2. 透過 Telegram Bot 驗證

使用者將驗證碼傳送給 Telegram Bot 的私人對話。

Bot 必須從收到的 Telegram 訊息取得實際 Chat ID，並呼叫：

```text
POST /api/telegram/bind/confirm
Authorization: Bearer <TELEGRAM_BIND_API_TOKEN>
Content-Type: application/json
```

請求範例：

```json
{
    "code": "<綁定驗證碼>",
    "chat_id": "123456789"
}
```

後端驗證成功後建立正式綁定紀錄。

### 3. 解除綁定

```text
DELETE /api/telegram/bind
```

使用者只能解除自己的綁定。

解除綁定後也會取消尚未使用的驗證碼。

### 綁定安全機制

- 使用高隨機性的一次性驗證碼。
- 資料庫只儲存驗證碼的 SHA-256 雜湊值。
- 驗證碼有效期限為五分鐘。
- 驗證成功後不可重複使用。
- 重新申請時使舊驗證碼失效。
- 使用資料庫交易完成驗證及驗證碼消耗。
- 防止同一 Chat ID 重複驗證綁定不同帳號。
- 使用獨立的服務 Token。
- 未驗證帳號不得接收警報。

原本直接設定的 Chat ID 必須重新完成綁定驗證。

實際 Telegram Bot 串接及端對端測試仍需與組員共同完成。

## Access Logging 存取日誌

後端自動將 /api/ 路徑下的 API 請求記錄至 access_logs 資料表。

### 記錄內容

- 伺服器 UTC 時間
- 操作者類型：anonymous、user、service
- 已驗證的使用者 ID
- 使用者角色
- HTTP Method
- API 路由樣板
- 裝置 ID（適用時）
- 目標使用者 ID（適用時）
- HTTP 狀態碼
- 連線來源 IP

成功登入、登入失敗、登出、越權存取、權限變更及服務請求均可被記錄。

### 隱私保護

應用程式存取日誌不記錄以下資料：

- 明文密碼
- 密碼雜湊
- Session ID
- Cookie
- 服務 Token
- Telegram 驗證碼
- Telegram Chat ID
- 健康資料內容

日誌寫入失敗時會透過應用程式記錄錯誤，不會因此取代原本的 API 回應。

因此，資料庫故障期間可能缺少部分日誌。

正式部署使用反向代理時，應確認來源 IP 的可信任代理設定，避免只記錄到代理伺服器的位址。

## 資料安全機制

- MQTT 雙向 TLS 客戶端身分驗證
- TLS 憑證及主機名稱驗證
- MQTT Topic 與資料內容一致性驗證
- 裝置 ID 格式限制
- 參數化 SQL 查詢
- bcrypt 密碼雜湊
- 登入失敗鎖定
- 登入時間差防護
- Session 過期與撤銷
- RBAC 角色存取控制
- 裝置層級權限限制
- 安全 Session Cookie 設定
- 獨立服務 Token
- 使用時間差防護函式比對 Token
- Telegram 帳號控制權驗證
- 存取日誌
- 敏感資料回應快取限制

## 測試結果

### M1 測試

- [x] Flask 伺服器啟動
- [x] MQTT 連線及訂閱
- [x] Vitals 健康資料儲存
- [x] Heartbeat 心跳訊息處理
- [x] 伺服器 last_seen 更新
- [x] 缺少必要欄位時拒絕資料
- [x] 裝置 ID 不一致時拒絕資料
- [x] 無效 JSON 拒絕處理
- [x] 無效心率資料拒絕處理

### M2 測試

| 測試項目 | 通過 |
|---|---:|
| 登入及 Session 驗證 | 8/8 |
| Dashboard API | 10/10 |
| 通知接收者資料庫操作 | 9/9 |
| Alert Recipient API | 9/9 |
| **合計** | **36/36** |

其他驗證項目包括憑證有效期限檢查、憑證與私鑰配對、CA 憑證簽章驗證、MQTT TLS Client 初始化，以及 MQTT 輸入驗證。

### M3 測試

| 測試項目 | 通過 |
|---|---:|
| 登入鎖定 | 16/16 |
| Session 過期及撤銷 | 11/11 |
| bcrypt 登入時間差防護 | 5/5 |
| 密碼長度限制 | 12/12 |
| RBAC 資料庫功能 | 27/27 |
| RBAC API 整合 | 31/31 |
| 存取日誌 | 18/18 |
| Telegram 綁定驗證 | 25/25 |
| 帳號與裝置初始化工具 | 16/16 |
| **合計** | **161/161** |

API 功能測試使用 Flask Test Client、暫存 SQLite 資料庫及模擬服務請求完成。

以上為各開發階段累計的本機測試成果，不代表最新版本已執行一次完整回歸測試，也不代表整個系統已完成全面安全性驗證。

## 待整合與安全強化事項

- [ ] Port 8883 MQTT 雙向 TLS 實際連線
- [ ] 移除過渡期間的 Port 1883 存取
- [ ] 異常健康資料判斷與心跳檢查整合
- [ ] Telegram Bot 綁定及實際通知傳送
- [ ] HTTPS 部署及 Secure Cookie 驗證
- [ ] 儀表板權限管理介面整合
- [ ] 專用 CSRF 防護檢查及實作
- [ ] SQLite 資料庫檔案權限強化
- [ ] 最終回歸及安全攻擊測試

在完成必要存取權限及整合測試之前，不得使用真實健康資料進行測試。

## 後續開發里程碑

### M4：部署與安全測試

- Ubuntu VM 部署
- 資料庫檔案權限強化
- 系統端對端整合測試
- 安全攻擊模擬及防護驗證
- 測試截圖與證據整理

### M5：最終文件與簡報

- 最終功能確認
- 整合文件整理
- Demo 流程準備
- 期末報告與簡報

## 版本控制與開發規範

- 使用獨立 Feature Branch 進行開發。
- 透過 Pull Request 進行程式碼審查及合併。
- 不提交私鑰、帳號密碼、服務 Token、SQLite 資料庫及 Python 虛擬環境。
- 正式部署必須使用 TLS 保護的 MQTT 與 HTTPS。
- 開發期間使用暫存資料庫及模擬測試資料。


### M3 最終回歸測試

最新本機後端版本已通過 36/36 項回歸測試。

於專案根目錄執行：

python tests/test_backend_m3.py

實際 MQTT、HTTPS 與 Telegram Bot 端對端整合仍待完成。