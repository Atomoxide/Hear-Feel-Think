# M0 · Siyin 流式 PCM 验收

2026-12-03，Windows x64，Siyin 1.1.0 Portable，RTX 3070（8 GB），Python 3.12.10，HTTPX 0.28.1。使用已经运行的网关，合成前引擎就绪，队列为 0。

## 接口与样本

`GET /v1/health` 返回 `ok=true`、`engine.engine=ready`、`sample_rate=24000`、`channels=1`、`format=pcm_s16le`。`GET /v1/voices` 返回当前和默认音色 `si`。

适配器向 `http://127.0.0.1:9881/v1/text-to-speech/si/stream` 发起一次 Bearer 鉴权的 POST。JSON 字段为 `text`、`speed=0.88`、`output_format=pcm`、`sample_rate=24000`。三句在同一请求中提交。

> 今天我们用一段固定的中文检查语音合成，先读出第一句话，再留意后面的声音是否继续传来。第二句话稍微长一些，我们希望在整段内容还没有接收完的时候，就已经拿到可以播放的第一批音频。最后一句读完以后，我们会核对收到的字节数，并记录从发起请求到音频流结束一共用了多长时间。

## 客户端观测

从开始迭代 `stream_pcm` 起使用 `perf_counter()` 计时，包含创建 HTTP 客户端和建立连接。响应头由适配器的 DEBUG 日志标记。首块和 EOF 分别在调用者取得第一块和正常结束迭代时记录。

| 事件 | 距开始 | 观测 |
|---|---:|---|
| 收到响应头 | 0.314 秒 | HTTP 200，`Content-Type: audio/pcm`，`Transfer-Encoding: chunked` |
| 取得首块 PCM | 2.710 秒 | 12,284 字节 |
| EOF | 5.568 秒 | 共 650 块，1,390,080 字节 |

用下方复测命令再次提交相同文本，响应头在 0.288 秒到达，首块在 1.406 秒到达，3.829 秒收完。两次的首块大小、总块数与总字节数均一致。

格式响应头为 `X-Sample-Rate: 24000`、`X-Channels: 1`、`X-Format: pcm_s16le`、`X-Voice: si`、`X-Postprocess: raw`。每块都含完整的 16 位样本。总字节数除以每秒 48,000 字节得到 **28.960 秒**音频。首块比 EOF 早 **2.857 秒**（按原始时间戳计算）。本轮测量到后端取得裸 PCM 为止，浏览器起播时刻留到 M2 测量。

| 故障输入 | 验证方式 | 结果 |
|---|---|---|
| 错误 Bearer 密钥 | 同一真实网关 | HTTP 401，适配器抛出 `TtsAuthError` |
| HTTP 200、`audio/pcm`、正文为空 | HTTPX 模拟传输 | 首次取块即抛出 `TtsError`，消息含 `empty PCM` |

## 复测

在仓库根目录运行 PowerShell，创建 Python 3.12 虚拟环境并安装 `requirements.txt`。将 Siyin 界面显示的密钥通过当前后端进程环境变量 `SIYIN_API_KEY` 提供。网关和音色默认为上述值，可用 `SIYIN_BASE_URL` 和 `SIYIN_VOICE` 覆盖。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

在同一个 PowerShell 窗口运行以下片段。时间均为秒，首行计时来自收到响应头时触发的日志。脚本消费全部 PCM 并统计字节数。

```powershell
$OutputEncoding = [Text.UTF8Encoding]::new($false)
@'
import asyncio
import logging
from time import perf_counter
from backend.tts import stream_pcm

text = "今天我们用一段固定的中文检查语音合成，先读出第一句话，再留意后面的声音是否继续传来。第二句话稍微长一些，我们希望在整段内容还没有接收完的时候，就已经拿到可以播放的第一批音频。最后一句读完以后，我们会核对收到的字节数，并记录从发起请求到音频流结束一共用了多长时间。"

class Headers(logging.Handler):
    def emit(self, record):
        print(f"headers {perf_counter() - start:.6f}s", record.getMessage(), flush=True)

async def measure():
    global start
    total = blocks = 0
    start = perf_counter()
    async for chunk in stream_pcm(text):
        if not blocks:
            print(f"first {perf_counter() - start:.6f}s", len(chunk), "bytes", flush=True)
        assert len(chunk) % 2 == 0
        blocks += 1
        total += len(chunk)
    print(f"EOF {perf_counter() - start:.6f}s", blocks, "blocks", total, "bytes")

logger = logging.getLogger("backend.tts")
logger.setLevel(logging.DEBUG)
logger.addHandler(Headers())
asyncio.run(measure())
'@ | .\.venv\Scripts\python.exe -X utf8 -
```
