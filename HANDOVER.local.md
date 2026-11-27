# StageTTS 当前状态（2026-11-27）

## 运行方式

```powershell
# 后端（8000）
cd E:\StageTTS
Start-Process .\.venv_backend\Scripts\python.exe -ArgumentList '-m','uvicorn','backend.main:app','--host','127.0.0.1','--port','8000'

# 前端（5173）
cd E:\StageTTS\frontend
Start-Process node -ArgumentList 'node_modules/vite/bin/vite.js','--port','5173'
```

引擎默认 GPT-SoVITS（9880，按需自动拉起）。CosyVoice 3 在设置里可切回（9881）。

## 代码基线

- 上游基线：`7f4c1c8`（Duskydream/StageTTS）
- 冻结补丁提交：`e2c8429`
- 之后的功能提交：虚拟舞台 P2-1、角色音色库 P2-2
- 旧分支备份：`local/wip-2026-11-27b`（迁移前的本地改动）

## 已完成的改动

### 配音链路
- 翻译四道闸门：缺 id 报告、语言残留检测、术语降级、单段补译
- 参考音构建脚本：`scripts/build_rate_refs.py`、`scripts/build_refs_from_lines.py`（拼接同角色台词、降噪、按语速分档）
- 音色 EQ：`backend/services/timbre_eq.py`（按高频占比对齐，上限 +2dB）
- 参考音过短补静音到 3 秒；缺失/异常时回落原声
- 时间轴后移工具：`scripts/ripple_fit.py`
- 孤儿 TTS 进程回收：合成路径 + 解析预检
- schema 放宽：`emotion_refs` 支持 `neutral@slow|mid|fast` 分档键

### 虚拟舞台（P2-1）
- `backend/services/avatar_actions.py`：13 个动作白名单 + Live2D 参数映射 + 口型包络
- 接口：`/api/avatar/catalog`、`/api/projects/{id}/avatar/cues`、`/api/avatar/models`
- 前端：`frontend/src/components/stage/VirtualStage.tsx`
  - 口型、情绪、动作驱动；参数名兼容层（新式/旧式大写）
  - 模型自带动作与表情绑定（`.motion3` / `.exp3`）
  - 全身适配 + 缩放、动作/表情试演按钮
- 模型：Haru、**hibiki（全身，含手臂）**、Hiyori、Mark、Natori、Rice（Free Material License）

### 角色音色库（P2-2）
- 接口：`/api/projects/{id}/characters/{speaker}/refs`
- 界面：角色面板「音色库」——时长/语速/音量、试听、删除、体检警告
- 每个角色可绑定自己的 Live2D 模型

## 未完成

- **P2-3 任务持久化**：任务状态仍在内存，后端重启丢失（计划 SQLite）
- 角色卡片墙（总览）
- 官方 Cubism SDK 渲染层（当前用 pixi 封装，功能已够用）

## 常用排查

```powershell
# 端口占用
Get-NetTCPConnection -State Listen -LocalPort 8000,5173,9880,9881

# 后端日志
Get-Content D:\work\main_backend.err.log -Tail 40

# 前端日志
Get-Content D:\work\frontend.err.log -Tail 30

# 422 请求体抓取（UI 保存失败时）
Get-Content D:\work\422_dump.json
```

## 回退

```powershell
git log --oneline -15                 # 查看提交
git checkout <commit>                 # 整体回退
git checkout <commit> -- <path>       # 单文件回退
```
