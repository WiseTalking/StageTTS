# StageTTS 本机环境配置记录（2026-11-23）

> 本机环境备忘，未被 .gitignore 忽略；提交前请删除。

## 1. 安装位置

| 用途 | 路径 | 版本 |
| :--- | :--- | :--- |
| 仓库 | `E:\StageTTS` | `01b05e5` |
| 主后端 venv | `E:\StageTTS\.venv_backend` | Python **3.12.10** |
| 解析环境 env_parse | `E:\StageTTS\env_parse` | Python 3.12，torch **2.7.1+cu128**、whisperx 3.7.2、pyannote.audio 3.4.0 |
| GPT-SoVITS 源码 | `E:\AI\GPT-SoVITS` | `6d51ffc` |
| GPT-SoVITS venv | `E:\AI\GPT-SoVITS\.venv_tts` | Python 3.12，torch **2.7.1+cu128** |
| Banquet 源码 / 权重 | `E:\AI\bandit-v2` / `checkpoints\banquet-split.ckpt` | `d5563d9`，MD5 `4ac581d6…` ✅ |
| pyannote 权重副本 | `E:\AI\pyannote` | segmentation-3.0、wespeaker、pipeline config |
| nltk 数据 | `E:\AI\nltk_data` | punkt_tab |
| 复现脚本 | `E:\AI\_setup\*.ps1` | 下载/解压/预置缓存的脚本 |
| 模型缓存 | `E:\StageTTS\hf_cache` | hub 内已预置 whisper-small、zh 对齐模型、pyannote 三件套 |
| 环境变量 | `E:\StageTTS\backend\.env` | 含哨兵 token，勿提交 |

Python 3.12 位置：`%LOCALAPPDATA%\Programs\Python\Python312`。
`D:\Python313` 缺 `venv`/`ensurepip`；Python 3.14 缺 `audioop`（`pydub` 会报错），故统一用 3.12。

## 2. 本机不可达的站点与绕法

| 站点 | 现象 | 绕法 |
| :--- | :--- | :--- |
| `github.com` | 直连超时 | git 用 `gh-proxy.com` 前缀；仓库内已配 `insteadOf`，`git pull` 自动改写 |
| `huggingface.co` | 不可达 | 文件走 `HF_ENDPOINT=https://hf-mirror.com`；权重改从 **ModelScope** 取 |
| `hf-mirror` 大文件 | 限速 ~90KB/s，偶发 429 | 大权重统一走 ModelScope（约 6MB/s） |
| `zenodo.org` | 本机 DNS 解析失败 | AliDNS DoH 查 IP + `curl --resolve zenodo.org:443:<IP>` |
| `raw.githubusercontent`（nltk 数据） | 不可达 | 用 `gh-proxy.com` 前缀取 `nltk_data` 包 |
| PyPI 慢 | — | `-i https://pypi.tuna.tsinghua.edu.cn/simple` |

## 3. Stage3（pyannote 说话人聚类）为什么不需要 HF Token

本机进不去 huggingface.co，拿不到 token。做法是完全离线：

1. 从 **ModelScope** 下载 pyannote 三个仓库（`speaker-diarization-3.1` 的 config、
   `segmentation-3.0`、`wespeaker-voxceleb-resnet34-LM`）。
2. 按 HF 缓存布局预置到 `E:\StageTTS\hf_cache\hub`（`models--org--repo/snapshots/localpin/…` + `refs/main`）。
3. `backend/.env` 里设 `PYANNOTE_CACHE=E:/StageTTS/hf_cache/hub` —— pyannote 用的是自己的缓存目录，
   不是 `HF_HUB_CACHE`，不设这个会报 "cannot find the requested files in the local cache"。
4. `env_parse\Lib\site-packages\sitecustomize.py` 做两件垫片工作（不改仓库代码）：
   - 在导入 huggingface_hub **之前**把 `backend/.env` 灌进进程环境（否则 `HF_ENDPOINT` 会被固化成 huggingface.co）；
   - 把 `use_auth_token=` 翻译成 `token=`（huggingface_hub ≥0.30 已删除该旧参数，pyannote 3.4.0 还在用）。
5. `backend/.env` 里 `HF_TOKEN=offline-cache-local-models` 只是让 `parse_worker` 不跳过 Stage3 的哨兵值。
   **拿到真实 token 后直接替换即可，其余不用改。**

字级对齐同样离线：`jonatasgrosman/wav2vec2-large-xlsr-53-chinese-zh-cn`（含 tokenizer 文件）
已从 ModelScope 预置进缓存，`punkt_tab` 在 `E:\AI\nltk_data`（`NLTK_DATA` 指向它）。

## 4. 已验证

| 环节 | 结果 |
| :--- | :--- |
| backend 依赖 / 测试 | pytest 21 passed, 1 skipped |
| `GET /api/health` | `ffmpeg` `banquet_configured` `hf_token_configured` 均 true |
| Stage1 Banquet（cuda） | 12.68s 样例分出 18 个窗口、四轨 WAV |
| Stage2 WhisperX | ASR（small/int8）+ 字级对齐均通过，23 个词级时间戳 |
| Stage3 pyannote（cuda） | 离线加载成功，两说话人样例正确切成 2 段 2 角色 |
| Stage4 LLM | `deepseek-chat` 实测连通，2/2 条台词翻译成英文（emotion/action 正常回填） |
| TTS `/tts` | 200，4.48s WAV；`ensure_tts_running/stopped` 起停验证通过 |
| 端到端 | `workers/parse_worker.py` 跑完 12.68s 双说话人 mp4，输出合法 `script.json` |
| 前端 | `pnpm dev` 200，`tsc --noEmit` 通过 |

## 5. 密钥与剩余事项

- **LLM 已配置**：`backend/.env` 的 `LLM_API_KEY` 指向 DeepSeek 官方端点（`deepseek-chat`），实测可用。
  换网关只改 `LLM_BASE_URL` / `LLM_MODEL`。
- `HF_TOKEN=offline-cache-local-models` 是哨兵值，不是真 token（见第 3 节）。
- 两个 `.env` 里出现的密钥都只落在本文件系统：`backend/.env` 已被 `.gitignore` 第 29 行忽略。
  若曾把密钥贴到聊天/截图里，建议在平台侧轮换。

## 6. 启动

```powershell
# 后端
cd E:\StageTTS
.\.venv_backend\Scripts\Activate.ps1
uvicorn backend.main:app --host 127.0.0.1 --port 8000

# 前端
cd E:\StageTTS\frontend
pnpm dev            # http://localhost:5173 （Vite 只听 localhost）
```

GPT-SoVITS 不用手动起：`TTS_AUTO_MANAGE=1` 会在合成前拉起、解析前关闭（8GB 显存串行接力）。
手动排查：
```powershell
cd E:\AI\GPT-SoVITS
.\.venv_tts\Scripts\python.exe api_v2.py -a 127.0.0.1 -p 9880 -c E:\StageTTS\backend\tts_v2.yaml
```
手动起的 9880 后端不会替你关，跑解析前要先停掉。

## 7. 可回收空间

`E:\AI\GPT-SoVITS\_dl`（约 5GB 安装包）解压后不再需要，可删。

## 8. 解析引擎：MOSS（2026-11-25 配置完成）

| 项 | 值 |
| :--- | :--- |
| 环境 | `E:\AI\env_moss`（Python 3.12，torch/torchaudio `2.8.0+cu128`，transformers `5.6.0`），约 7.8 GB |
| 模型 | `E:\AI\moss_models\moss-transcribe-diarize`，revision `10304d9267…`，1.7 GB，**safetensors SHA-256 = `9a0ceb4a…` 与文档一致** |
| 清单 | 同目录 `download_manifest.json`（20 文件逐个 sha256）+ `custom_code_review.json`（3 个官方 modeling 文件哈希） |
| 配置 | `.env`: `PARSE_BACKEND=moss`、`ENV_PARSE_PYTHON=E:/AI/env_moss/Scripts/python.exe`、`MOSS_MODEL_PATH`、`MOSS_REVISION`、`MOSS_TORCH_VERSION`、`MOSS_TRANSFORMERS_VERSION`、`MOSS_CUSTOM_CODE_APPROVED=1` |

- `MOSS_CUSTOM_CODE_APPROVED=1` 表示允许 `trust_remote_code` 执行该快照自带的 3 份 modeling 文件（哈希已记录，仅对这个固定 revision 有效）。
- 实测：12.68s 双人素材 → `200`，2 段 / 4 个角色，Stage4 还完成了“声学特征 + MOSS GPU 批量校对参考音”。
- MOSS 只给**段级时间戳 + 匿名 S01/S02**，没有词级对齐，也不能跨窗口确认身份（见 docs/moss_setup.md）。
- **回滚到 legacy**：`PARSE_BACKEND=legacy` + `ENV_PARSE_PYTHON=E:/StageTTS/env_parse/Scripts/python.exe`（legacy 的 Banquet/WhisperX/pyannote 环境仍完好，模型 medium+int8 已缓存）。

## 9. 配音引擎：CosyVoice 3（端口 9881）

| 项 | 值 |
| :--- | :--- |
| 仓库 | `E:\AI\CosyVoice`（`074ca6d`，含 `third_party/Matcha-TTS` 子模块） |
| 环境 | `E:\AI\env_cosyvoice`（Python **3.10.11**，torch/torchaudio `2.8.0+cu128`），约 8.1 GB |
| 模型 | `E:\AI\cosyvoice_models\Fun-CosyVoice3-0.5B-2512`，5.05 GB（含 `CosyVoice-BlankEN` 子目录） |
| 配置 | `.env`: `COSYVOICE3_ROOT/PYTHON/MODEL_DIR/API_URL` |

- **偏离官方依赖**：仓库锁 `torch==2.3.1`（cu121），RTX 5060 需要 cu128，故换成 2.8.0+cu128；linux-only 包（deepspeed/tensorrt）剔除；另补装 `lightning==2.2.4`、`openai-whisper==20231117`（后者需先 `setuptools<81` + `--no-build-isolation` 才能编译）。
- 手动启动：`E:\AI\env_cosyvoice\Scripts\python.exe workers\cosyvoice3_server.py -a 127.0.0.1 -p 9881 --model-dir E:\AI\cosyvoice_models\Fun-CosyVoice3-0.5B-2512 --cosyvoice-root E:\AI\CosyVoice`（显存约 2.19 GB，加载约 40s）
- 切换引擎：`PUT /api/settings/tts {"engine":"cosyvoice3"}`（或设置页），切回 `gpt_sovits` 会停掉当前引擎。
- 实测：`/tts` 返回 `200`、4.64s 音频（推理 5.5s）；后端整链合成 `seg0` → `ready`、5.32s、无错误。

## 10. 新增的可回收空间

- `E:\AI\wheels`（6.4 GB）：两个环境安装用的 torch wheel，装完即可删。

