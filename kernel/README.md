# kernel – Linux 核心模組（Netfilter 連線速率限制）

`mqtt_synlimit` hooks Netfilter (`NF_INET_LOCAL_IN`, **IPv4 and IPv6**) and counts TCP SYN packets
(new connection attempts) to the broker's TLS port **8883**, per source IP.
If one IP sends more than `max_syn` SYNs within `window_ms`, the extra SYNs are
dropped and one line per window is written to `dmesg`.

每個來源 IP 在 `window_ms` 內最多 `max_syn` 個新連線（SYN）；超過的直接在核心丟棄並記錄到 dmesg，
避免大量 TLS 握手拖垮 Mosquitto。

| 參數 | 預設 | 說明 |
|---|---|---|
| `port` | 8883 | 要保護的 TCP port |
| `max_syn` | 10 | 每個來源 IP 每個時間窗允許的 SYN 數 |
| `window_ms` | 1000 | 時間窗長度（毫秒） |

## 1. 準備（Ubuntu VM，只做一次）

```bash
sudo apt update
sudo apt install -y build-essential linux-headers-$(uname -r) python3
```

**載入任何模組前先建 VM 快照。**

## 2. M1 檢查：hello 模組

```bash
cd kernel/hello
make
sudo insmod hello.ko
sudo dmesg | tail -3        # 應看到 hello: module loaded
sudo rmmod hello
```

## 3. 編譯與載入 mqtt_synlimit

```bash
cd kernel
make
sudo insmod mqtt_synlimit.ko                 # 預設值
# 或自訂：sudo insmod mqtt_synlimit.ko max_syn=5 window_ms=1000
sudo dmesg | grep mqtt_synlimit              # loaded, port=8883 ...
lsmod | grep mqtt_synlimit
sudo rmmod mqtt_synlimit                     # 卸載時會印出總共看到/丟掉幾個 SYN
```

## 4. 測試

需要有程式在聽 8883：真的 Mosquitto，或另開一個終端機跑測試用 listener
（不要用 `python3 -m http.server`，它的佇列只有 5，同時 50 個連線會自己失敗）：

```bash
python3 tests/syn_burst.py --serve --port 8883
```

```bash
# 未載入模組：50 個同時連線全部成功
python3 tests/syn_burst.py --host 127.0.0.1 --port 8883 --count 50

# 載入模組後：同一秒內約 10 個成功，其餘 40 個被丟棄
sudo insmod kernel/mqtt_synlimit.ko
python3 tests/syn_burst.py --host 127.0.0.1 --port 8883 --count 50
sudo dmesg | grep mqtt_synlimit
# mqtt_synlimit: DROP SYN from 127.0.0.1 to port 8883 (more than 10 SYN in 1000 ms)

# IPv6 也會被擋（M2 review #1）：
python3 tests/syn_burst.py --host ::1 --port 8883 --count 50
sudo dmesg | grep mqtt_synlimit
# mqtt_synlimit: DROP SYN from ::/64 to port 8883 (more than 10 SYN in 1000 ms)

# 正常裝置不受影響：模擬器一般只連一次
```

截圖：`syn_burst.py` 前後對照＋`dmesg` 的 DROP 行 → 放到 `docs/`。

## 設計說明（報告用）

- **Hook 點**：`NF_INET_LOCAL_IN`、`NF_IP_PRI_FIRST` → 封包送進 TCP 協定堆疊之前就處理，Mosquitto 完全看不到被丟的連線。
- **只看 SYN（SYN=1、ACK=0）**：已建立連線的正常資料不受影響。
- **固定大小雜湊表（256 格）**：攻擊者偽造再多來源 IP，記憶體用量也不會增加。
- **dmesg 限流**：每個來源每個時間窗只記一行，避免攻擊順便灌爆 log。
- **IPv4＋IPv6**：兩個 hook（`NFPROTO_IPV4`、`NFPROTO_IPV6`）共用同一張表；IPv4 位址存成 IPv4-mapped IPv6（`::ffff:a.b.c.d`）。IPv6 會跳過擴充標頭（`ipv6_skip_exthdr`）再找 TCP header，所以不能用 IPv6 繞過（M2 review #1）。IPv6 以 **/64 前綴**當作一個來源：一台主機通常擁有整個 /64，若用完整位址當 key，攻擊者每個 SYN 換一個位址就能一直拿到新額度（M3 review）。
- **雜湊碰撞**：雜湊用 `jhash`＋載入時隨機 seed（攻擊者猜不到哪些 IP 會落在同一格）。時間窗還沒結束時，落在同一格的其他來源會**共用計數**而不是重置，兩個攻擊者無法輪流發送讓計數一直歸零（review #2）。代價：無辜的 IP 若剛好和攻擊者同一格也會被限制（寧可錯擋，不漏放）。

## 已知限制（報告請註明）

- **偽造大量來源 IP 的 SYN flood**：每個 IP 只送幾個 SYN，就不會超過單一來源的門檻。對策：開啟 SYN cookies（Ubuntu 預設已開），確認：
  ```bash
  sysctl net.ipv4.tcp_syncookies     # 應為 1
  ```
- **固定時間窗**：在窗口交界前後各送 10 個，短時間內最多可通過 2×`max_syn` 個（review #4）。改用滑動視窗或 token bucket 可以改善；demo 規模可接受。
- 只保護本機（`LOCAL_IN`），不處理轉送的封包。
