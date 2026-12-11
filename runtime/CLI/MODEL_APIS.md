# 模型 API 清单与填写方法

所有模型凭据统一写入数据后端 `../RoofTop-Data-Backend/config/configure_list.json`（应用端中转连接配置位于 `./config/api_config.json`）。固定工作流使用非流式输出：`stream: false`。模型路由文件只保存凭据引用、任务顺序和限额，不保存明文供应商 Key。

目录：清单与限额；接口协议；填写配置；接入状态。

## 清单与限额

核对日期：2026-10-11。模型名称和能力以对应官方文档为准。

| 用途 | API Model ID | RPM | TPM |
| --- | --- | --- | --- |
| Agent、研究规划、多角色模拟和报告 | `deepseek-flash` | 沿用原配置 | 沿用原配置 |
| 中英文图表理解与文本核对 | `gpt-6-astra` | `null` | `null` |
| 视频逐句转写、句子/词时间戳 | `qwen3-asr-flash-filetrans` | 100 | `null`，官方未列此项 |
| 音频语义与图表片段定位、可选的视频理解 | `qwen3.8-omni-flash` | 30,000 | 2,000,000，北京基础档 |

Qwen 数值来自[官方限流表](https://help.aliyun.com/zh/model-studio/rate-limit)。北京地域 Omni 的 TPM 是[动态档位](https://help.aliyun.com/zh/model-studio/quota-management)：月消费不超过 10 万元为 200 万，10万—100万元为 500 万，超过100万元为 1,000 万；当前采用基础档。[ASR 模型页](https://help.aliyun.com/zh/model-studio/qwen3-asr-flash-filetrans)仅列 RPM 100，没有可填写的官方 TPM 数字。

`null` 代表平台不设本地上限，不代表供应商没有限流。Astra 按用户要求两项均为 `null`；服务端返回 RPM/TPM 限流时仍等待后重试原模型。旧配置的 `0` 可读取，保存时统一为 `null`。

ASR 返回原生时间戳，Omni 负责语义，Astra 负责截图核对。这三项各管一件事，避免仅靠语言模型估计时间来裁图。截图、音频分离和 HTML 排版使用本地程序，不需要模型 API。

## 接口协议

`api_style` 决定 URL 后缀和请求 JSON，`stream` 决定是否逐段输出，两者是不同设置。

| 模型 | `api_style` | Base URL 结尾 | 实际追加路径 |
| --- | --- | --- | --- |
| GPT-6 Astra | `responses` | `/v1` | `/responses` |
| Qwen3.8 Omni | `responses` | `/compatible-mode/v1` | `/responses` |
| Qwen3 ASR Filetrans | `dashscope_asr_async` | `/api/v1` | `/services/audio/asr/transcription` |

Qwen 的 `https://业务空间.cn-beijing.maas.aliyuncs.com/compatible-mode/v1` 同时是 OpenAI 兼容协议入口；选择 Responses 完全匹配这个地址。[官方 Responses 文档](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-responses)和 [Omni 非流式示例](https://help.aliyun.com/zh/model-studio/qwen-omni)均明确支持该方式。Astra 的图片请求见 [OpenAI 文档](https://developers.openai.com/api/docs/guides/images-vision)。

平台调用固定发送 `stream: false`，不自动改成流式。ASR Filetrans 使用异步任务并查询完整结果，也不是流式输出；其地址不能用 `/compatible-mode/v1`。

## 填写配置

数据后端凭据入口：`../RoofTop-Data-Backend/config/configure_list.json`（历史修改备份位于 `../RoofTop-Data-Backend/config/backups/`）。DeepSeek 等原有条目保持不变。项目内模板只保留占位符。

填写凭据文件中的：

| 字段 | 怎么填 |
| --- | --- |
| `model` | 默认已填官方 Model ID；若供应商另有模型 ID，按其文档填写 |
| `base_url` | 官方或已选供应商的 Base URL；不要附上 `/responses` 等调用路径 |
| `api_key` | 将 `<your API KEY>` 替换为密钥 |
| `rpm` / `tpm` | 正整数表示本地上限；不设上限写 JSON 的 `null`，不加引号 |
| `stream` | 固定为 `false` |
| `api_style`、`tasks` | 已填调用协议和平台用途；协议不同请附供应商文档，不只改模型名 |

阿里云示例使用北京地域：将 `<your WorkspaceId>` 换成控制台业务空间 ID，并使用同地域 Key。两个 Qwen 模型若已在同一地域和业务空间开通，可以填相同 Key。ASR Base URL 以 `/api/v1` 结尾，Omni 以 `/compatible-mode/v1` 结尾，不要混用。

只编辑对应模型条目，不用整份模板覆盖已有 JSON 数组。填入 Key 本身不会触发调用；在“设置 → 模型路由”选择凭据引用后，由具体任务发起请求。

## 接入状态

- Astra：已有图片 Responses 适配；路由已改为引用统一文件中的 `gpt-6-astra`，不再依赖 `OPENAI_API_KEY`。两项本地限额均为 `null`。
- ASR Filetrans：已实现异步提交、原任务轮询和结果下载，返回句子与词级时间戳。接口测试显式使用阿里云免费临时上传；持续采集仍需稳定的音频存储与任务恢复入口。`qwen_asr` 与 `dashscope_asr_async` 是不同协议。
- Qwen3.8 Omni：已补非流式 Responses 音频 Base64 输入，以及视频 URL 输入；本地视频直接调用还需要上传后取得可访问 URL。模型已列入路由候选，未自动加入任何任务链。
- 2026-10-11 已用 21.04 秒合成视频完成三接口实测，均成功：Filetrans 3.70 秒，Omni 5.92 秒，Astra 34.08 秒；输出含 3 段转写与 1 张通过核对的图表。结果在 `data_lake/research/video_api_smoke/20261011/`，不是 B站长视频验收。

凭据条目中的 `tasks` 是用途标签；实际任务顺序和运行限额以数据后端 `config/rooftop_model_routes.json` 为准，在“设置 → 模型路由”中修改。

## B站视频转图文

已连接数据后端时，在应用端根目录提交任务。视频下载、转写、核图和入库均由独立数据后端执行；应用端不需要供应商密钥：

```text
python -m app.cli --json models status
```

可选 `--transcription-task`、`--understanding-task`、`--vision-task` 指定后端任务名，默认分别为 `audio_transcribe`、`audio_understand`、`chart_verify`。相同 BV 号和任务组合重复提交会返回原任务；明确需要重新转换时传入新的 `--request-key`。读取 `--job` 不触发新模型请求。

结果存入后端 MongoDB，HTML 和图表位于后端 `data/assets/`，任务素材位于 `data/operator-work/`。成功后返回“财经资料库”的文章链接。原音轨无损保留，模型读取 120 秒以内的16 kHz单声道片段；每次上传不超过14 MB。只有核对通过的图表进入文章，原始时间戳和模型调用记录留在元数据中。

尚未配置数据后端时，原本机转换模式继续可用：`--run --api` 读取本地模型路由，也可用 `--speech-model`、`--audio-model`、`--chart-model` 临时指定三个模型。旧结果仍在 `data_lake/research/video_articles/BV号/`。

下载参考 [video-downloader](https://github.com/BingkangShi/video-downloader) 的 Standard 模式（提交 `83c666dd5e0eae2d4fffb879fbc7b9cac183d53d`），使用 yt-dlp 和已安装的 FFmpeg。视频算子单独声明资源预算，不修改平台现有轮询或下载并发设置。

## 重跑短视频验收

在项目根目录运行。准备素材不计费；第二条命令会调用上述三个 API，结果写入指定目录，不进入真实研究资料库。每次选择新的目录；同目录中已成功的阶段不会重复调用。

```text
python -m app.cli --json models status
```

已提交但中断的 ASR 任务记录在 `asr-task.json`，测试入口不会直接重提同一任务。临时文件只用于短测，上传后 48 小时自动清理，见[官方临时上传说明](https://help.aliyun.com/zh/model-studio/get-temporary-file-url)。
