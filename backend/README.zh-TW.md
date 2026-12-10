# 獨居長者安全物聯網健康監測系統 — 後端

[English](README.md) | 繁體中文

物聯網安全技術｜第四組期末專題

## M1：後端雛形

### 已實作功能

- Flask 後端伺服器
- MQTT Client 訊息接收
- SQLite 資料庫
- 健康資料（vitals）接收與儲存
- 裝置心跳訊息（heartbeat）處理
- 裝置自動登記
- 使用伺服器 UTC 時間記錄 last_seen
- JSON 資料格式驗證
- 裝置 ID 一致性驗證
- 參數化 SQL 查詢，防止 SQL Injection
- MQTT 自動重新連線

## 系統架構

```text
Python 模擬裝置
       |
       | MQTT
       v
Mosquitto Broker
       |
       | Subscribe
       v
Python MQTT Client
       |
       | 資料驗證
       v
SQLite 資料庫
       |
       v
Flask 後端 API
```

## 開發環境

- Python 3.12
- Flask
- paho-mqtt
- SQLite（Python 內建）
- Mosquitto MQTT Broker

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

若 PowerShell 限制指令碼執行，可於目前工作階段執行：

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

Linux / macOS：

```bash
source .venv/bin/activate
```

### 3. 安裝必要套件

```bash
python -m pip install -r requirements.txt
```

## 執行方式

先確認 Mosquitto Broker 已啟動，再執行：

```bash
python app.py
```

Flask 預設執行位址：

http://127.0.0.1:5000

## MQTT 連線設定

| 環境變數 | 預設值 | 說明 |
|---|---|---|
| MQTT_HOST | 127.0.0.1 | Broker 位址 |
| MQTT_PORT | 1883 | Broker 連接埠 |

Port 1883 僅供本機開發與測試使用。

TLS 加密及憑證身分驗證將於 M2 實作。

## MQTT Topic

後端訂閱以下兩種 Topic：

| Topic | 用途 |
|---|---|
| elder/+/vitals | 接收裝置健康資料 |
| elder/+/heartbeat | 接收裝置心跳訊息 |

其中 + 為 MQTT 單層萬用字元，可接收不同裝置發布的訊息。

### 健康資料格式（vitals）

```json
{
    "device_id": "device01",
    "timestamp": "2026-12-08T20:00:00+08:00",
    "heart_rate": 80,
    "fall": false,
    "motion": true
}
```

| 欄位 | 說明 |
|---|---|
| device_id | 裝置唯一識別碼 |
| timestamp | 裝置產生資料的時間 |
| heart_rate | 每分鐘心跳次數（BPM） |
| fall | 是否發生跌倒 |
| motion | 是否偵測到動作 |

### 心跳訊息格式（heartbeat）

```json
{
    "device_id": "device01"
}
```

收到 heartbeat 時，後端只更新裝置的 last_seen，不會新增健康紀錄。

目前 heartbeat 格式為本機測試使用的格式，正式整合時須與裝置模擬程式確認一致。

## SQLite 資料庫

後端啟動時會自動建立 health_monitor.db 及必要資料表。

### devices — 裝置資料表

| 欄位 | 型別 | 說明 |
|---|---|---|
| device_id | TEXT | 裝置 ID（主鍵） |
| last_seen | TEXT | 伺服器最後收到有效訊息的時間 |

### vitals — 健康紀錄資料表

| 欄位 | 型別 | 說明 |
|---|---|---|
| id | INTEGER | 自動遞增主鍵 |
| device_id | TEXT | 裝置 ID（外鍵） |
| timestamp | TEXT | 裝置提供的時間 |
| heart_rate | INTEGER | 心率 |
| fall | INTEGER | 跌倒狀態 |
| motion | INTEGER | 動作狀態 |
| received_at | TEXT | 伺服器接收時間 |

devices 與 vitals 為一對多關係。

last_seen 與 received_at 均使用伺服器 UTC 時間，而非裝置自行提供的 timestamp，避免偽造裝置時間影響在線狀態判斷。

## API 介面

| HTTP Method | Endpoint | 功能 |
|---|---|---|
| GET | / | 查詢後端服務狀態 |
| GET | /api/health | 檢查後端是否正常運作 |

目前僅提供基本測試 API。

網頁儀表板所需的資料查詢 API 將於 M2 實作。

## 資安機制

### JSON 資料驗證

檢查收到的訊息是否為合法 JSON，以及是否包含必要欄位與正確資料型別。

### 裝置 ID 一致性驗證

確認 MQTT Topic 中的裝置 ID 與 JSON 內的 device_id 一致，避免資料被錯誤歸屬至其他裝置。

### 參數化 SQL 查詢

使用參數化 SQL 指令操作資料庫，避免將外部輸入直接拼接至 SQL 指令，降低 SQL Injection 風險。

### 伺服器時間紀錄

使用伺服器接收時間更新 last_seen，避免裝置透過偽造 timestamp 影響後續離線判斷。

### Retained 訊息處理

忽略收到時帶有 retain 標記的 MQTT 訊息，避免訂閱時收到的舊保留訊息被視為新的裝置活動。

## 資料庫查詢測試

查詢裝置清單：

```bash
python -c "from database import get_devices; import json; print(json.dumps(get_devices(), indent=4))"
```

查詢指定裝置的健康紀錄：

```bash
python -c "from database import get_vitals; import json; print(json.dumps(get_vitals('device01'), indent=4))"
```

## M1 測試結果

- [x] Flask 伺服器正常啟動
- [x] 基本 API 正常回傳
- [x] MQTT Broker 連線成功
- [x] MQTT Topic 訂閱成功
- [x] vitals 健康資料接收成功
- [x] SQLite 健康資料儲存成功
- [x] heartbeat 心跳訊息接收成功
- [x] last_seen 正確更新
- [x] 缺少必要欄位的訊息遭拒絕
- [x] 裝置 ID 不一致的訊息遭拒絕
- [x] 非法 JSON 訊息遭拒絕
- [x] 非法心率數值遭拒絕
- [x] 非法資料未寫入資料庫

以上為 Windows 本機開發環境的測試結果，尚未進行完整跨組員整合測試。

## 開發進度

### M1 — 後端雛形（12/9）

- [x] Flask 基礎伺服器
- [x] MQTT Client
- [x] SQLite 資料庫
- [x] 健康資料儲存
- [x] 心跳訊息處理
- [x] last_seen 更新
- [x] 本機功能測試

### M2 — 核心功能（12/13）

- [ ] 產生 Private Key 與 CSR
- [ ] MQTT TLS 憑證連線（8883）
- [ ] 登入系統
- [ ] bcrypt 密碼雜湊
- [ ] 網頁儀表板 API
- [ ] 警報接收者名單 API
- [ ] 小型整合測試

### M3 — 安全功能（12/17）

- [ ] 登入失敗鎖定
- [ ] RBAC 角色存取控制
- [ ] 家屬管理存取權限
- [ ] 存取日誌

### M4 — 系統整合與測試（12/20）

- [ ] Ubuntu VM 部署
- [ ] 後端資安測試
- [ ] 測試結果與截圖佐證
- [ ] Demo 流程準備

### M5 — 簡報與展示（12/23）

- [ ] 全體功能檢查
- [ ] 專題簡報
- [ ] 展示演練

## 版本控制與安全規範

- 使用 feature/backend 分支開發。
- 透過 Pull Request 進行程式碼審查及合併。
- 不提交 Python 虛擬環境。
- 不提交 SQLite 資料庫。
- 不提交私鑰、憑證或環境變數檔案。
- 正式執行環境須使用 TLS 加密連線。

## 後端開發負責人

李冠成

第四組｜物聯網安全技術期末專題
