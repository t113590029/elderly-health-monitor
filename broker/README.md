# broker – Mosquitto 設定（TLS + mTLS + ACL）

## 版本需求

已在 **Mosquitto 2.1.4** 測試。本設定使用 `listener_allow_anonymous`（2.1 起新增），舊版本需改用 `per_listener_settings`。

## 啟動

```bash
/opt/homebrew/opt/mosquitto/sbin/mosquitto -c broker/mosquitto.conf -v
```
- `mosquitto.conf` 使用**絕對路徑**，換機器（例如 VM）需修改 `cafile` `certfile` `keyfile` `acl_file`。
- `acl` 檔案權限必須是 `600`：`chmod 600 broker/acl`（Git 不保存權限，clone 後要重設）。

## 連接埠

| Port | 說明 | 狀態 |
|---|---|---|
| 1883 | 只限本機、不加密、匿名 | 過渡期，M3 移除 |
| 8883 | TLS 1.2 以上＋必須出示小組 CA 簽發的憑證（mTLS） | 正式使用 |

## 安全設定

| 設定 | 防禦的攻擊 |
|---|---|
| `require_certificate true` | 沒有憑證的連線在 TLS 握手階段就被拒絕 |
| `use_identity_as_username` | 身分取自憑證 CN，不信任客戶端自己填的帳號 |
| `use_username_as_clientid` | Client ID 強制等於 CN，防止冒用 Client ID 把別人踢下線 |
| ACL `pattern write elder/%u/...` | 裝置只能寫自己的 topic，不能偽造別人的數據 |
| ACL `user backend` | 後端只能讀、不能寫；`pattern` 對所有使用者生效，因此另加 `topic deny elder/backend/#` |
| `max_packet_size 1024` | 超大封包直接斷線，防止資源耗盡（DoS） |

## 連線範例（8883）

```bash
mosquitto_pub -h localhost -p 8883 \
  --cafile certs/ca.crt --cert certs/dev01.crt --key certs/dev01.key \
  -t elder/dev01/vitals -m '{"heart_rate":80}'
```

## 測試結果（2026-12-10）

| 測試 | 預期 | 結果 |
|---|---|---|
| dev01 有憑證，寫自己的 topic | 成功 | ✅ TLSv1.3 / AES-256-GCM |
| 沒有憑證 | 拒絕 | ✅ `peer did not return a certificate` |
| dev02 用 `-i dev01` 冒充 Client ID | 被改回 dev02 | ✅ `connected as dev02` |
| dev02 寫 `elder/dev01/vitals` | 拒絕 | ✅ `Denied PUBLISH` |
| 2000 bytes 封包 | 斷線 | ✅ `oversize packet` |
| backend 讀 `elder/+/vitals` | 成功 | ✅ 收到 dev01 資料 |
| backend 寫 `elder/backend/vitals` | 拒絕 | ✅ `Denied PUBLISH` |
| backend 寫 `elder/dev01/vitals` | 拒絕 | ✅ `Denied PUBLISH` |
