# Windows 半实时语音对话 · 开发交接规格

**交接日期**　2026-12-03　｜　**第一版目标**　用户在浏览器说一轮中文，停顿后看到转写，并在 LLM 回答完成前听到「祀」的第一句回复。

## 1. 从哪里接手

本期在同一台 Windows 主机原生开发与运行。浏览器负责采集和播放，新增一个 FastAPI 进程管理 STT、对话和音频转发。LLM 通过远程 API 调用。TTS 复用已经运行的 Siyin 1.1.0 Portable。WSL 调试留到接口稳定以后。

| 状态 | 交接时的事实或决定 |
|---|---|
| 本机已核实 | Windows Python 3.12.10、Node 24.20.0、Git 2.53.0 可用。`GET http://127.0.0.1:9881/v1/health` 返回 `ok=true`、音色 `si`、引擎 `ready`，GPU 为 RTX 3070。 |
| 已跑通 | 通过 `9881` 的完整 WAV 和流式 PCM 接口都拿到了有效音频。一次 222 字测试中，首批 PCM 在 2.70 秒到达，7.76 秒收完，对应音频 51.18 秒。此数据只覆盖 TTS 网关请求，不能用作整轮对话延迟承诺。 |
| 已决定 | 浏览器 VAD、Windows 后端、远程 LLM、Siyin 流式 TTS。第一版采用半双工，助手播完后再收下一轮。 |
| 本规格建议 | 前端使用 TypeScript，后端使用 FastAPI 和 faster-whisper。`8000`、下文的应用 API、文件名与调参值都是待实现的约定。 |
| 待落实 | LLM 厂商、模型 ID 和凭据；CUDA 运行库与 STT/TTS 共用 8 GB 显存的实测；实际麦克风上的中文断句。可先用固定回复完成音频联调。 |

**第一个可以交付的成果**是打开 `http://127.0.0.1:8000`，用麦克风说一段中文，停顿后页面显示转写。实现这一阶段只需要 VAD、STT 和应用后端。

## 2. 拉取清单与修改边界

| 组件 | 从哪里取得 | 第一版如何接入 / 在哪里二次开发 |
|---|---|---|
| 浏览器 VAD | npm `@ricky0123/vad-web`，含 Silero ONNX 模型；推理使用 `onnxruntime-web`。[封装源码](https://github.com/ricky0123/vad) · [浏览器安装与资源说明](https://docs.vad.ricky0123.com/user-guide/browser/) · [Silero 上游](https://github.com/snakers4/silero-vad) | 应用的 `web/src/mic.ts` 管理权限、开关、切段参数、WAV 编码。只有需要修改检测算法或底层采集时才拉取封装源码。 |
| STT | PyPI `faster-whisper`，转写权重单独取得。[源码与 GPU 安装说明](https://github.com/SYSTRAN/faster-whisper) · [多语言 small 权重](https://huggingface.co/Systran/faster-whisper-small) | 在 `backend/stt.py` 创建一个常驻模型。先用多语言 `small`，中文模式用 `language="zh"`。本机默认尝试 `cuda / int8_float16`。 |
| 应用后端 | PyPI `fastapi`、`uvicorn`、`httpx`、`python-multipart`。[FastAPI](https://github.com/fastapi/fastapi) · [HTTPX](https://www.python-httpx.org/async/) | `backend/main.py` 提供同源页面和 API；`backend/turns.py` 管对话历史、轮次、分句和取消。 |
| LLM | 选定厂商后，使用其流式 HTTP API 或官方 SDK。接手时没有指定供应商。 | `backend/llm.py` 暴露 `stream_reply(messages)`，产生增量文本。厂商鉴权、事件解析、模型名称全部留在这里。 |
| Siyin | 使用本机 `C:\Users\Brandon\Desktop\Siyin-1.1.0-portable\app`。源码和发布包分开提供。[仓库](https://github.com/Arutoria2024/Siyin) · [发布包](https://github.com/Arutoria2024/Siyin/releases) · [模型与运行时](https://github.com/Arutoria2024/Siyin/blob/main/MODEL_AND_RUNTIME.md) | `backend/tts.py` 只依赖网关协议。需要改 Siyin 时另建源码 checkout。网关入口为 `app/services/gateway/gateway.py`，分段和引擎调用在 `app/services/core.py`，进程启动在 `app/monitor/monitor.py`。 |
| 浏览器播放 | 浏览器原生 Web Audio。[AudioBufferSourceNode](https://developer.mozilla.org/en-US/docs/Web/API/AudioBufferSourceNode) | `web/src/player.ts` 把 PCM 转成 Web Audio 样本，并在同一播放时钟上连续调度。`web/src/turn.ts` 更新界面并协调麦克风。 |

### Windows 初始化命令

以下是**给后续实施者执行的命令**。从新建的应用项目根目录运行 PowerShell。前端示例选用 Vite 的 vanilla TypeScript 模板，首次创建用 `npm create`，之后从项目检出时改用 `npm ci`。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install fastapi uvicorn httpx python-multipart faster-whisper huggingface-hub
npm.cmd create vite@latest web -- --template vanilla-ts
Push-Location web
npm.cmd install --save-exact @ricky0123/vad-web@0.0.31 onnxruntime-web@1.22.0
Pop-Location
```

上面的 VAD 与 ONNX Runtime Web 版本取自浏览器封装的官方示例。若使用本地模型资源，按对应版本文档将 ONNX、worklet、WASM 及配套 `.mjs` 复制到 `web/public/vendor/`，并设置 `baseAssetPath` 和 `onnxWASMBasePath`。在开发者工具的 Network 面板确认这些请求从本机返回 200，然后再关闭外网测试 VAD。[资源部署说明](https://docs.vad.ricky0123.com/user-guide/browser/)

将 STT 模型下载到项目外的缓存或项目的 `models/`。以下写法会同时打印本次下载使用的精确 revision，重建时可直接使用该值。第一次成功转写后，提交 `web/package-lock.json`，并在干净的虚拟环境中保存后端依赖版本。权重与真实密钥留在本机。

```powershell
.\.venv\Scripts\python.exe -c "from huggingface_hub import HfApi,snapshot_download; r='Systran/faster-whisper-small'; rev=HfApi().model_info(r).sha; print(rev); snapshot_download(r, revision=rev, local_dir='models/faster-whisper-small')"
.\.venv\Scripts\python.exe -m pip freeze | Set-Content -Encoding ascii requirements-windows.lock.txt
```

GPU 路径依赖匹配的 CTranslate2、CUDA 12 的 cuBLAS 和 cuDNN 9；按选定 wheel 随附说明核对 Windows DLL 与 PATH。Siyin 走 Vulkan，Siyin 能合成只能证明 TTS 路径正常。用一段有声 WAV 验证 CUDA 转写并遍历返回的 `segments` 才算 STT 成功；必要时先用 `cpu / int8` 隔离 GPU 依赖问题。测 GPU 时让 Siyin 和 STT 同时驻留，记录峰值显存及两者轮流推理时的耗时。[faster-whisper 安装与运行示例](https://github.com/SYSTRAN/faster-whisper#gpu)

若要改上游，将需要的仓库克隆到项目外或 `upstream/`，保留自己的补丁分支。普通应用开发用上面的发行包即可。下列命令用于获得可读、可修改的源码，Siyin 与本机发布包的版本对应关系以发布记录和运行时锁为准。[Siyin 运行时版本锁](https://github.com/Arutoria2024/Siyin/blob/main/docs/runtime-lock.json)

```powershell
git clone https://github.com/Arutoria2024/Siyin.git upstream/Siyin
git clone https://github.com/ricky0123/vad.git upstream/vad
git clone https://github.com/SYSTRAN/faster-whisper.git upstream/faster-whisper
git -C upstream/Siyin rev-parse HEAD
```

## 3. 进程、配置与启动顺序

| 运行位置 | 地址 | 用途 |
|---|---|---|
| Windows 浏览器 + 应用后端 | `http://127.0.0.1:8000` | 用户入口。FastAPI 提供前端构建产物和 `/api/*`。Vite 开发服务器可将 `/api` 代理到这里。 |
| Siyin HTTP 网关 | `http://127.0.0.1:9881` | 应用调用的 TTS 上游。`GET /v1/health`、`GET /v1/voices`、`POST /v1/text-to-speech/si/stream`。 |
| Siyin 内部依赖 | `127.0.0.1:9880` 和 `127.0.0.1:9882` | 分别是推理引擎与文本处理服务，由 Siyin 启动流程管理。 |
| LLM 服务 | 由厂商提供的 HTTPS 地址 | 仅由后端访问。对话历史、system 指令、模型与凭据也由后端管理。 |

启动顺序为 Siyin → 检查 `/v1/health` 的 `ok` 和 `engine.engine` → 启动应用后端 → 用浏览器打开应用并点击“开始对话”。页面应在用户点击时申请麦克风权限并激活 AudioContext。前端生产构建由 FastAPI 同源托管，挂在根路径的静态路由放在 `/api` 路由之后。[浏览器麦克风条件](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) · [FastAPI 静态文件](https://fastapi.tiangolo.com/tutorial/static-files/)

| 后端配置项（拟定） | 初始值 / 来源 |
|---|---|
| `SIYIN_BASE_URL` / `SIYIN_VOICE` | `http://127.0.0.1:9881` / `si` |
| `SIYIN_API_KEY` | 在 Siyin 界面取得，放在后端进程环境。请求使用 `Authorization: Bearer <key>`。 |
| `STT_MODEL_PATH` / `STT_DEVICE` / `STT_COMPUTE_TYPE` | `models/faster-whisper-small` / `cuda` / `int8_float16` |
| `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | 选定供应商后填写；固定回复开发模式可跳过这三项。 |

实施后从根目录启动应用的预期命令如下。交接时可立即运行的是前两行，后两行依赖下文的应用实现。

```powershell
curl.exe -fsS http://127.0.0.1:9881/v1/health
curl.exe -fsS http://127.0.0.1:9881/v1/voices
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

## 4. 一轮对话的接口契约

### 收音与转写

`MicVAD.onSpeechEnd(audio)` 提供 16 kHz 单声道 Float32Array。前端对样本限幅到 [-1, 1]，编码为**带 RIFF/WAVE 头的 16 位小端 PCM**。STT 收取整段音频。初始参数用 `redemptionMs=700`、`preSpeechPadMs=300`、`minSpeechMs=160`。第一项决定停顿多久提交，第二项保留词首，第三项影响“嗯”“对”等短回答能否通过。保存这三项为前端配置，使用用户自己的麦克风调优。[VAD 回调](https://docs.vad.ricky0123.com/user-guide/api/) · [参数定义](https://docs.vad.ricky0123.com/user-guide/algorithm/)

**第一阶段 API**　`POST /api/transcribe` 接受 `multipart/form-data`，字段 `audio` 为上述 WAV 文件。成功返回 `{"text":"你好。"}`。静音或空转写返回 `{"text":""}`，页面恢复收音。后端创建模型一次，在工作线程中完成转写和生成器遍历。该接口与正式轮次共用 `stt.py`。

**正式轮次 API**　建议 `POST /api/turn`。表单包含 `audio`、`session_id`、`turn_id`，后两者由浏览器生成 UUID。一次点击开始新对话时生成 session，每次提交语音时生成 turn。同一 session 同时只接受一个生成任务，重复或忙碌返回 `409`。正式轮次只上传一次、只转写一次。

M1 实现后，可从项目根目录用下列单行 PowerShell 请求独立测 STT。把 `utterance.wav` 替换为刚从浏览器导出的有声测试文件。

```powershell
curl.exe -fsS http://127.0.0.1:8000/api/transcribe -F "audio=@utterance.wav;type=audio/wav"
```

### LLM 与 TTS 的交接

1. 后端按 `system`、已有的 `user/assistant` 历史、本轮 `user` 转写构造消息。把历史按会话隔离，第一版放在内存。LLM 适配器将厂商流统一为追加文本。
2. `turns.py` 可立即把增量显示在页面。朗读时先积累到 `。！？` 等自然句界，过长无句号时在合适的逗号处分段，流结束时提交尾句。用 `“你好，今天有什么安排？我可以帮你整理”` 验证完整问句和没有句号的尾句均被朗读一次。
3. 继续读取 LLM 流，同时将适合朗读的文本送入有界 FIFO 队列。单个 TTS 消费者按句序调用 Siyin。每句从 HTTP 正文逐块读取，有数据即转发。队列满时对生产者施加背压。
4. 每段发给 Siyin 的是确定的文本。正式接口把音色放在 URL 中。下面是 **Siyin 已有协议**，输出为裸 PCM，`24000 Hz / mono / signed int16 little-endian`。24 kHz 时每秒 48,000 字节。网关可能在推理完成前就发出 HTTP 200；空流或读取中断按错误处理。[Siyin HTTP API 第 5–7 节](https://github.com/Arutoria2024/Siyin/blob/main/docs/接入规范/API.md)

```http
POST /v1/text-to-speech/si/stream HTTP/1.1
Authorization: Bearer <SIYIN_API_KEY>
Content-Type: application/json

{"text":"你好，今天有什么安排？","speed":0.88,"output_format":"pcm","sample_rate":24000}
```

### 应用后端 → 浏览器（拟定协议）

第一版让 `POST /api/turn` 返回 `application/x-ndjson`。浏览器通过 `fetch` 消费响应流，同时取得字幕和音频。每个 UTF-8 JSON 对象占一行，均带 `type` 与 `turn_id`。PCM 块独立做 Base64 编码，额外带宽约三分之一，方便本机首版复用一个 HTTP 连接。这个封装只存在于应用和浏览器之间，Siyin 的上游响应始终作为二进制读取。

| 事件 | 数据及前端行为 |
|---|---|
| `transcript` | `text` 为最终用户转写。空转写直接跟 `done`，跳过 LLM 和 TTS。 |
| `assistant.delta` | `text` 为新增片段，追加到本轮字幕。 |
| `audio.start` | 每轮首块前发送一次，携带 `sample_rate:24000`、`channels:1`、`format:"s16le"`。 |
| `audio.chunk` | `seq` 从 0 连续递增，`pcm_b64` 为这一块的数据。后端在字节层拼接残留，确保每块含完整的 16 位样本。 |
| `done` / `error` | 每轮一个终止事件。`done` 表示后端已发完；`error` 含 `stage`、可显示的 `message`。如果连接提前关闭且没有终止事件，页面显示中断。 |

浏览器用流式 TextDecoder 并保留未收全的行，一次网络读取可能带有半行或多行。解码 PCM 后将样本除以 32768，按 **24 kHz 源采样率**创建 AudioBuffer，再按 AudioContext 的同一时钟排队。起播缓冲先设 0.5 秒，约 24,000 字节。音频开始播放之前可能已经收到模型文字，界面可先显示字幕。

校验音频或检查会话冲突时，在响应流开始前返回相应的 HTTP 4xx。流开始后用 `error` 终止；上游密钥和原始响应头不写入客户端错误。后端收到当前轮完整 LLM 文本并成功发出全部音频后，才将这一对 user/assistant 消息提交到历史。失败或取消的轮次单独标记，下一轮上下文跳过未提交的回复。

**何时再开麦**　用户提交后立即暂停 VAD。`done` 到达后还要等播放器队列排空、最后一个音源触发 `ended`，再恢复监听。点击“停止”时清空待播音频、停止已调度音源、取消 fetch，后端关闭上游流并清理待合成句子；忽略过期 `turn_id` 的迟到数据。Siyin 断开连接后底层推理可能仍在收尾。首版不支持自动插话打断。[上游取消语义](https://github.com/Arutoria2024/Siyin/blob/main/docs/接入规范/API.md)

## 5. 开发顺序与验收

| 里程碑 | 具体测试 | 通过条件 |
|---|---|---|
| M0 · 独立验证 Siyin | `/v1/health`、`/v1/voices`，再向流式接口 POST 三句中文。记录收到头、首个非空 PCM 字节、EOF 三个时刻。 | `si` 可选；响应为 `audio/pcm`；正文非空且字节数为偶数。较长文本可观测到首批音频先于 EOF。 |
| M1 · 麦克风 → 字幕 | 安静房间各说一遍“好”“我想问一下……明天的天气”，再做静音和键盘声测试。先在页面回放 VAD 切出的录音，然后接 `/api/transcribe`。 | 能区分录音截断和 STT 误识别；正常语句只有一条转写，拒绝麦克风权限时有可操作提示。记录短回答漏检及半句误切。 |
| M2 · 固定回复 → 扬声器 | 用固定两句回复代替 LLM，测试长句、尾句无标点、停止播放及连续三轮。 | 顺序正确、无漏尾，第一段可提前起播；扬声器声音不会触发下一轮；停止后不会继续播旧音频。 |
| M3 · 接真实 LLM | 填入供应商配置，测“我叫小林”再问“我刚说我叫什么？”。模拟 LLM 超时、Siyin 401、音频传输中断。 | 历史归属正确，首句就进入 TTS，错误能回到可收音状态；播放过的内容不会被自动重放。 |
| M4 · 性能与交付 | 冷启动一轮，再用固定的一组短句和长句连续测至少十轮。保存依赖锁、模型 revision、GPU/驱动信息及分阶段实测。 | 分开报告冷/热耗时、实际播放延迟和峰值显存。首次联调后用实测设产品目标。 |

**延迟记录**　浏览器用单调时钟记录最后一帧人声、VAD 提交、收到首个 PCM、实际起播和播完。后端记录 STT 完成、LLM 首 token、首个可朗读句、向 Siyin 发请求和收到首 PCM。用 `turn_id` 关联两侧事件，分别计算本进程内的时间差。首 token、HTTP 响应头和首个可播放样本是三个不同的测量点。

**已有故障线索**　`9881` 报 `500` 且正文里有 `engine HTTP 403 / ref_audio_path`，曾是另一份独立 `gsv_server.exe` 占了 `9880`，拒读 Siyin 音色目录。先用 `netstat -ano` 查监听 PID，再用 `Get-Process -Id <PID>` 看可执行文件路径。优先让 Siyin 管理它自己的运行栈。复用独立引擎时核对音色、模型和 `--allow-path`；这台机已验证参考音频位于 `app\models\voices\si\ref_si.wav`。TTS 听起来速度翻倍或降调时，先对照 **16 kHz 输入**和 **24 kHz 输出**两条链路的采样率。

## 6. 交接完成时应留下什么

- 可复现的 Windows 启动入口、前后端依赖锁、STT 模型来源与 revision；配置示例只含字段名和示意值。
- 一份匿名化的验收记录，包含使用的麦克风、短句/长句结果、显存和分阶段延迟。已知故障至少注明失败阶段和恢复方式。
- LLM 供应商与模型选择仍由项目负责人决定。GPU 与 CPU 后备方案以 M1/M4 实测为准。将来调试 WSL 时，从后端 `SIYIN_BASE_URL` 和模型路径入手，保留浏览器协议。
