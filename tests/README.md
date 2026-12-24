# tests – 攻擊與安全性測試腳本

| 檔案 | 測試內容 | 結果 |
| --- | --- | --- |
| `test_alert.py` | 警報規則：跌倒立即通知、心率連續 3 次異常、離線 60 秒、5 分鐘冷卻、發送失敗釋放冷卻、警報收件人選擇 | 20/20 通過 |
| `test_backend_m3.py` | 後端安全：bcrypt、登入鎖定、Session、RBAC、跨家庭存取、醫師授權與撤銷、Telegram 綁定碼、存取紀錄 | 36/36 通過 |
| `syn_burst.py` | 同時送出大量 TCP 連線，測試 kernel module `mqtt_synlimit` | 未載入 50/50 成功；載入後 10 成功、40 丟棄 |

## 執行方式

```bash
pip install -r backend/requirements.txt

python tests/test_alert.py        # unittest，不需要 broker 或網路
python tests/test_backend_m3.py   # 使用暫存 SQLite，不會動到正式資料庫
```

兩個測試都不會真的送出 Telegram 訊息，也不需要 `.env`。

## SYN flood 測試（Ubuntu VM）

```bash
# 終端機 1：測試用監聽程式
python3 tests/syn_burst.py --serve --port 8883

# 終端機 2：送出 50 個連線
python3 tests/syn_burst.py --host 127.0.0.1 --port 8883 --count 50
python3 tests/syn_burst.py --host ::1 --port 8883 --count 50   # IPv6
```

| 參數 | 預設 | 說明 |
| --- | --- | --- |
| `--serve` | — | 啟動測試監聽程式 |
| `--host` | `127.0.0.1` | 目標位址 |
| `--port` | `8883` | 目標連接埠 |
| `--count` | `50` | 同時連線數 |
| `--timeout` | `0.5` | 每個連線等待秒數 |

載入／卸載模組的步驟見 `kernel/README.md`。

## 手動安全測試（結果見各資料夾 README）

| 測試 | 預期結果 | 說明 |
| --- | --- | --- |
| 無憑證連 8883 | TLS 握手失敗 | `broker/README.md` |
| dev02 寫入 dev01 topic | Denied PUBLISH | `broker/README.md` |
| 已撤銷的 dev03 連線 | certificate verify failed | `broker/README.md` |
| `/api/login` 每分鐘超過 5 次 | HTTP 429 | `deploy/nginx/elderly-health.conf` |
