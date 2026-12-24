# device – 穿戴式裝置模擬程式（Python / MQTT）

`simulator.py` 模擬長者配戴的智慧手錶，透過 **MQTT over TLS（8883，雙向憑證）** 把心率、跌倒、活動資料送到 broker。

## 前置需求

- Python 3、`pip install -r requirements.txt`（paho-mqtt 2.2.0）
- broker 已啟動（見 `broker/README.md`）
- `certs/` 內有：`ca.crt`、`<device>.crt`、`<device>.key`（由小組 CA 簽發，申請流程見 `certs/README.md`）

私鑰只在裝置本機產生，不上傳、不傳送。

## 使用方式

```bash
python device/simulator.py --device dev01                    # 正常資料
python device/simulator.py --device dev01 --mode high_hr     # 心率過高
python device/simulator.py --device dev01 --mode fall        # 第一筆資料為跌倒
python device/simulator.py --device dev01 --mode silent      # 不送資料（測試離線警報）
```

| 參數 | 預設 | 說明 |
| --- | --- | --- |
| `--device` | `dev01` | 裝置 ID，必須和憑證 CN 相同 |
| `--mode` | `normal` | `normal`／`high_hr`／`fall`／`silent` |
| `--interval` | `3` | 每幾秒送一筆 vitals |
| `--port` | `8883` | broker 連接埠 |
| `--cert`／`--key` | `certs/<device>.crt／.key` | 指定其他憑證（例如測試已撤銷的 dev03） |

## 模式說明

| 模式 | 心率 | fall | motion |
| --- | --- | --- | --- |
| `normal` | 65–90 | false | true |
| `high_hr` | 125–150 | false | true |
| `fall` | 65–90 | 第一筆 true | false |
| `silent` | 不送 vitals 也不送 heartbeat，60 秒後後端判定離線 | | |

## Topic 與資料格式

- `elder/<device>/vitals`：每 `--interval` 秒一筆
- `elder/<device>/heartbeat`：每 10 秒一筆

```json
{"device_id": "dev01", "timestamp": "2026-12-20T14:00:00Z",
 "heart_rate": 78, "fall": false, "motion": true}
```

broker 的 ACL（`pattern %u`）只允許每台裝置寫入自己的 topic；dev01 寫 `elder/dev02/...` 會被拒絕。

## 錯誤訊息

| 訊息 | 可能原因 |
| --- | --- |
| `無法連線（TLS 或網路錯誤）` | broker 未啟動、CA 不符或憑證過期 |
| `10 秒內沒有完成連線` | 憑證已被撤銷（CRL），或 broker 拒絕連線 |
