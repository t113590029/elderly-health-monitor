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

## 憑證撤銷（CRL）

裝置遺失或被偷時，持有者仍有合法憑證可以連線，所以要由 CA 撤銷，broker 才會拒絕。

### 設定
`mosquitto.conf` 的 8883 listener 加上：

~~~
crlfile /path/to/certs/ca.crl
~~~

CA 資料庫（index.txt、crlnumber、ca.cnf）只放在 CA 管理者本機的 `~/iot-ca-backup/ca-db`，不進 repo；`*.crl` 也被 .gitignore 擋掉，和其他憑證一樣手動部署。

### 撤銷流程

~~~bash
# 1. 在 CA 資料庫登記撤銷（原因：金鑰外洩）
openssl ca -config ~/iot-ca-backup/ca-db/ca.cnf -cert certs/ca.crt -keyfile certs/ca.key \
  -revoke certs/<device>.crt -crl_reason keyCompromise
# 2. 產生新的 CRL（由 CA 簽章，無法竄改）
openssl ca -config ~/iot-ca-backup/ca-db/ca.cnf -cert certs/ca.crt -keyfile certs/ca.key \
  -gencrl -out certs/ca.crl
# 3. 重新啟動 broker 讓它讀新的 CRL
~~~

### 測試結果（用測試裝置 dev03 模擬「手錶遺失」）

| 步驟 | 結果 |
|---|---|
| 撤銷前 dev03 連線 | `as dev03 (... u'dev03')`，資料正常轉給 backend |
| 撤銷後 dev03 連線 | broker：`certificate verify failed` → 斷線，連 MQTT 層都進不去 |
| `openssl verify -crl_check` dev03 | `error 23 ... certificate revoked` |
| `openssl verify -crl_check` dev01 | `OK`，dev01 仍正常連線，不受影響 |

### 注意
- CRL 有效期 30 天（`Next Update`）。過期後 broker 會拒絕所有裝置，正式環境要排程定期重新產生 CRL。
- broker 只在啟動時讀 CRL，更新後要重啟（或送 SIGHUP）。

## 部署到 VM（只開 8883）

`broker/mosquitto.vm.conf` 是 VM 專用設定：只開 8883（TLS + 雙向認證），不再開 1883；寫法相容 mosquitto 2.0 / 2.1。

### 需要放到 VM `certs/` 的檔案
- `ca.crt`、`ca.crl`（公開）
- `broker.crt`、`broker.key`（broker.key 用 scp 直接放到 VM，權限 600，不要經過 LINE／GitHub）

### 啟動
~~~bash
chmod 600 certs/broker.key broker/acl
mosquitto -c broker/mosquitto.vm.conf -v
~~~
注意：Ubuntu 18.04 的 apt 版 mosquitto 是 1.4，太舊，需要 2.0 以上。

### 本機測試結果（同一份設定，只把路徑和 port 改成本機）
| 測試 | 結果 |
|---|---|
| dev01（合法憑證） | 連線成功、資料正常 |
| dev03（已撤銷） | 被拒絕，10 秒內無法完成連線 |
| 沒有憑證 | `Error: The connection was lost` |
