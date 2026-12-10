# certs – 小組 CA 與憑證

> ⚠️ 本資料夾的 `.key` `.crt` `.csr` `.srl` 都被 `.gitignore` 擋住，**永遠不要 commit 私鑰**。
> CA 私鑰（`ca.key`）只存在 CA 管理者電腦，不透過 LINE / Email / 雲端傳送。

## 憑證一覽

| 憑證 | CN | 用途 | EKU |
|---|---|---|---|
| `ca.crt` | Group4 Root CA | 小組根憑證（公開，每個人都需要） | — |
| `broker.crt` | localhost | Mosquitto broker | serverAuth |
| `dev01.crt` / `dev02.crt` | dev01 / dev02 | 模擬裝置 | clientAuth |
| `backend.crt` | backend | 後端 | clientAuth |

## 組員申請憑證（例：後端）

1. 在**自己的電腦**產生私鑰與 CSR：
   ```bash
   openssl genrsa -out backend.key 2048
   openssl req -new -key backend.key -subj "/C=TW/O=Group4 IoT/CN=backend" -out backend.csr
   ```
2. **只把 `.csr` 傳給 CA 管理者**，`.key` 留在自己電腦。
3. 收到 `backend.crt` 和 `ca.crt` 後放進 `certs/`。

## CA 管理者簽發

```bash
openssl x509 -req -in backend.csr -CA ca.crt -CAkey ca.key -CAserial ca.srl \
  -days 365 -sha256 -extfile client.ext -out backend.crt
```
簽完後備份 `ca.srl`（序號紀錄，撤銷憑證時需要）。

## 擴充設定檔

- `broker.ext`：SAN（`localhost`、`127.0.0.1`）＋ `serverAuth`
- `client.ext`：`clientAuth`

由 CA 自行決定擴充欄位，**不直接複製 CSR 內的請求**，避免申請者夾帶 `CA:TRUE` 等權限。
