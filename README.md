[简体中文](README.md) | [English](README.en.md)

# Dual-Loop Orchestrator

**一个通用、零硬编码、面向多设备 / 多账号 / 多人协作的 Mode A 双智能体协调器（Skill + CLI）。**

基于 [codex-antigravity-dual-loop](https://github.com/Evanxy666-ux/codex-antigravity-dual-loop) 的本地 OS 文件锁状态机，把**多终端接力、多模块 `git worktree` 并行开发、主端集成与 Antigravity 独立巡检验收**整合成几条极简命令，彻底告别跨设备、换账号时的重复复制粘贴与人工盯盘。

```mermaid
flowchart TD
    U["发起人 / 导师 / 个人（主机 Antigravity）"] -->|首次询问确认路径与模块| B["dual-loop-orch bootstrap"]
    B --> W1["Worktree A · 模块 A 信箱"]
    B --> W2["Worktree B · 模块 B 信箱"]
    B --> WI["主仓库 · integration 总集成信箱"]

    C1["设备 1 / 账号 1 / 学生 A<br/>dual-loop-orch resume"] --> W1
    C1 -->|额度耗尽 pause → 换账号 resume| C2["设备 2 / 账号 2<br/>无缝接力租约"]
    C2 --> W1

    C3["学生 B / 协作者 B<br/>dual-loop-orch resume"] --> W2

    W1 & W2 -->|submit 自动算清单哈希并等待| AGY["主机 Antigravity 单一 10 分钟巡检<br/>dual-loop-orch patrol"]
    AGY -->|逐模块独立复测并签发 MODULE_APPROVED| WI
    AGY -->|有问题则打回重做（第 3 轮熔断）| W1
    HOST["主机整合 Codex<br/>summary + resume --role integrator"] --> WI
    WI --> AGY
```

---

## 为什么做这个工具？三大典型使用场景

### 1. 导师查验学生进度（科研 / 课程 / 实验项目）
- **不可抵赖的产物绑定**：每次提交（`dual-loop-orch submit`）自动绑定 `commit_sha`、`tree_sha` 与所有交付文件的 `release_manifest_sha256` 清单哈希，杜绝“口头说跑通了、代码却没提交”或版本对不上。
- **三层客观验收与自动巡检**：导师端只需在主机 Antigravity 开一个 10 分钟巡检（`dual-loop-orch patrol`）。无人提交时 `NO_OP` 零打扰；学生提交后，Antigravity 自动在独立 Worktree 复跑测试并把通过/打回意见写入 `HANDOFF_BOARD.md`。
- **一屏总览全局进度**：导师随时执行 `dual-loop-orch summary` 查看所有模块（或每位学生）当前所在阶段、最近一次提交哈希、返工轮次与阻塞原因。
- **3 轮返工熔断保护**：连续 3 次未通过自动进入 `BLOCKED_NEEDS_USER`，导师只需在真正卡壳时介入指导。

### 2. 多人合作项目（同项目多模块并行开发 + 统一集成）
- **一模块一 Worktree + 一模块一信箱**：各协作者通过 SSH/Xshell + `tmux` 连入中心主机对应的 `worktree` 目录，改各自模块互不踩文件、共享同一个 `.git` 历史；每个模块拥有独立的 OS 文件锁信箱，并发提交互不挤占。
- **主端自动汇总与合规合并**：主机上的整合 Codex 运行 `summary` 即可获取所有已拿到 `MODULE_APPROVED` 的模块及其**已锁定的提交哈希**，按确定版本合并进 `integration` 分支后跑全量测试并送终审。
- **极简终端交互**：无需在团队群里反复转发长提示词或路径参数，新成员进目录后一条 `dual-loop-orch resume` 自动拉出该模块在 `PLAN.md` 中的任务目标和上次被打回的问题。

### 3. 个人多设备 / 多账号切换（笔记本、台式机、主力主机）
- **彻底告别复制粘贴**：不用每次换电脑或切 Codex 账号时重新粘贴需求、`PLAN.md`、信箱路径和命令模板。`resume` 根据当前目录自动识别所属模块，用 `主机名 + CODEX_ACCOUNT + 模块名` 自动生成唯一 `--instance-id`。
- **一秒无痛交接租约**：账号 A 额度快耗尽时执行 `dual-loop-orch pause`，切到另一台电脑或账号 B 后执行 `dual-loop-orch resume` 即可立即接管租约继续干活；若旧会话忘停继续误写，会自动收到围栏退出码 `3` 停手，绝不脏写。
- **单机巡检托管全局**：只需在一台常开主机跑 Antigravity 巡检，其他电脑纯当无状态 Codex 工位（通过 SSH / Xshell 接入）。

---

## 核心特性

- **通用无硬编码**：不在技能里写死任何项目目录或模块划分；新项目启动时由主 Antigravity 主动询问确认后一键 `bootstrap`。
- **自动跨 Worktree 定位配置**：即使 `.dual-loop/orch.json` 尚未提交到 Git，各模块 Worktree 也能通过 `git --git-common-dir` 自动找到主仓库配置。
- **单线接力 & 多模块并行双支持**：`--modules-json` 为空时自动退化为单线多账号接力模式；传入模块清单时自动创建 Worktree 与分模块信箱。
- **纯 Python 标准库零依赖**：仅需 Python 3.10+ 与 Git，底层复用 [codex-antigravity-dual-loop](https://github.com/Evanxy666-ux/codex-antigravity-dual-loop) 的 `handoff_ctl.py`。

---

## 安装

### 前置条件
- Python `3.10+`
- Git
- 已安装 [codex-antigravity-dual-loop](https://github.com/Evanxy666-ux/codex-antigravity-dual-loop)（本脚本会自动在 `~/.gemini/config/skills/`、`~/.agents/skills/`、`~/.codex/skills/` 或 `$DUAL_LOOP_SKILL_DIR` 中查找其 `handoff_ctl.py`）

### macOS / Linux 一键安装

```sh
git clone https://github.com/mlffy-coco993/Codex-Antigravity-multi-device-collaboration-skill.git
cd Codex-Antigravity-multi-device-collaboration-skill
bash ./install.sh
```

`install.sh` 会自动完成：
1. 将 Skill 安装到 `~/.gemini/config/skills/dual-loop-orchestrator`、`~/.agents/skills/dual-loop-orchestrator` 与 `~/.codex/skills/dual-loop-orchestrator`；
2. 在 `~/.local/bin/dual-loop-orch` 安装终端快捷命令（若 `~/.local/bin` 不在 `PATH` 中会提示加入）；
3. 自动运行全部 `unittest` 回归测试验证通过。

### Windows PowerShell 一键安装

```powershell
git clone https://github.com/mlffy-coco993/Codex-Antigravity-multi-device-collaboration-skill.git
cd Codex-Antigravity-multi-device-collaboration-skill
.\install.ps1
```

---

## 快速上手

### 第 1 步：主 Antigravity 初始化项目（只做一次）
在 Antigravity 中新开会话并说：**「使用 `dual-loop-orchestrator` 帮我初始化双智能体协作」**，或直接运行：

```sh
dual-loop-orch bootstrap \
  --repo /path/to/repo \
  --handoff-root /path/to/handoffs/my-project \
  --modules-json '[
    {"name": "auth", "branch": "feat/auth", "test_cmd": "pytest tests/auth", "paths": ["src/auth"]},
    {"name": "ui", "branch": "feat/ui", "test_cmd": "npm test -- ui", "paths": ["src/ui"]}
  ]' \
  --integration-gates "CANDIDATE,TAG_AND_PUSH" \
  --create-worktrees \
  --write-plan
```

*(如果只需要**单线多账号接力**，省略 `--modules-json` 即可。)*

### 第 2 步：各设备 / 各 Codex 账号执行与接力

```sh
# 可选：标记当前终端使用的账号别名（用于自动生成 instance-id）
export CODEX_ACCOUNT=acct1

# 进入任意模块 worktree（或主目录），一条命令自动识别模块、领租约并输出任务上下文
dual-loop-orch resume

# 如需切设备或切账号，先主动让出租约（下个账号直接 resume 即可秒接）
dual-loop-orch pause --note "switch account"

# 开发自测完成后，一条命令自动算 commit/tree/manifest 哈希、提交并等待验收
dual-loop-orch submit --summary "完成 auth 模块并自测通过" --wait
```

### 第 3 步：主机 Antigravity 统一巡检 & 主机 Codex 集成

```sh
# 主机 Antigravity 每 10 分钟执行一次，扫描所有模块 + 集成信箱
dual-loop-orch patrol

# 主机查看所有模块批准状态与锁定 commit
dual-loop-orch summary

# 主机整合 Codex 认领总集成信箱并提交终审
dual-loop-orch resume --role integrator
dual-loop-orch submit --role integrator --summary "合并已通过模块并跑通全量测试" --wait
```

---

## 命令速查

| 命令 | 使用角色 | 作用 |
| --- | --- | --- |
| `dual-loop-orch bootstrap` | 主 Antigravity | 生成 `.dual-loop/orch.json`、创建 Worktree 与各信箱 |
| `dual-loop-orch summary` | 导师 / 负责人 / 整合 Codex | 查看全部模块状态、返工次数与已锁定的 `approved_commit_sha` |
| `dual-loop-orch resume` | 任意 Codex 账号 / 协作者 | 自动识别当前模块与账号、领取或接管租约并打印任务摘要 |
| `dual-loop-orch pause` | 当前 Codex 账号 | 释放当前租约以便其他设备/账号立即接手 |
| `dual-loop-orch submit` | 任意 Codex 账号 / 整合 Codex | 计算清单双哈希、提交成果并可选 `--wait` 阻塞等待裁决 |
| `dual-loop-orch patrol` | 主 Antigravity | 一条命令巡检全部模块与集成信箱 |

---

## 开源协议

[MIT License](LICENSE)
