# ORCA 工程队长 Skill

`orca-team-lead` 是一个显式调用的 Codex Skill，用于让队长通过真实 ORCA 信箱协调同一工作树内由用户手动创建的 Agent，以及经用户授权通过普通终端桥加入的外部 Agent。队长先就位待命；只有用户明确交办目标后才拆解、派单、监督、独立审查、修复和验收。

## 核心行为

- 首次加载只回复就位信息并待命，不主动读项目、扫描成员、创建看板或派单。
- 收到「招募」后核实队长地址与工作树，只输出一份包含真实信箱地址的成员入队提示词。
- 新成员通过 ORCA 信箱主动发送 `[REGISTER]`，队长回复 `[WELCOME]`，成员确认后继续待命。
- 外部 Agent 没有原生 ORCA 地址时，经用户明确授权可用专属普通终端和本地信箱桥入队；队长仍只生成提示词，不主动创建终端或模型 Agent。
- 只复用用户在当前工作树手动创建或明确授权接入的成员，不使用 `spawn_agent`、`worker-start`、`agent launch` 等方式创建成员。
- 历史任务、计划、旧看板、空闲成员和 `ready` 任务都不构成开工授权。
- 用户明确授权后，队长自主拆解、分配、监督、安排独立审查、返修和验收；目标完成后全员回到待命。
- 支持「全员待命」、ORCA 原生持久化 Run/Task 看板，以及项目外用户级看板文件兜底。
- 会话中断后，只有在用户要求继续/恢复并核对授权、状态和实际证据一致时才恢复工作。

完整规则见 [`SKILL.md`](SKILL.md)，看板与恢复细节见 [`references/task-board.md`](references/task-board.md)。

## 目录结构

```text
.
├── SKILL.md                     # Skill 主入口与完整行为规则
├── agents/
│   └── openai.yaml              # 显示信息与仅显式调用策略
├── references/
│   ├── task-board.md            # 持久化看板、证据与中断恢复规范
│   └── terminal-bridge.md       # 外部成员终端桥注册与收发协议
├── scripts/
│   ├── terminal_bridge.py      # 本地独立信箱桥（可选）
│   └── test_terminal_bridge.py # 无真实 ORCA 投递的离线测试
├── examples/
│   └── usage.md                 # 招募、入队、开发、待命与恢复示例
└── README.md                    # 安装、更新、验证与使用说明
```

## 环境要求

- 支持 `$CODEX_HOME/skills`（默认 `~/.codex/skills`）的 Codex 环境。
- 已安装并运行可用的 ORCA 桌面端或 CLI，包含 `orca worktree current`、`orca orchestration send/reply/check` 等命令。
- Git。原生 ORCA 入队不需要额外脚本。外部终端桥需要 Python 3.10+，仅使用 Python 标准库。

## 安装

安装目录名必须为 `orca-team-lead`，与 `SKILL.md` 中的 `name` 一致。

### Windows（PowerShell）

```powershell
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$skillDir = Join-Path $codexHome "skills\orca-team-lead"
New-Item -ItemType Directory -Force (Split-Path $skillDir) | Out-Null
git clone https://github.com/tokenis2017-cmyk/orca-lead-skill.git $skillDir
```

### macOS（Terminal）

```bash
CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"
mkdir -p "$CODEX_HOME/skills"
git clone https://github.com/tokenis2017-cmyk/orca-lead-skill.git \
  "$CODEX_HOME/skills/orca-team-lead"
```

安装后重载或新开一个 Codex 会话，再显式调用：

```text
请使用 $orca-team-lead 担任 ORCA 队长，先就位待命，等我下令。
```

如果使用其他 Skill 根目录，只需把仓库克隆到该目录下的 `orca-team-lead` 文件夹。

## 更新

更新只使用快进拉取，不强制覆盖本地改动。

### Windows（PowerShell）

```powershell
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$skillDir = Join-Path $codexHome "skills\orca-team-lead"
git -C $skillDir pull --ff-only
git -C $skillDir rev-parse HEAD
```

### macOS（Terminal）

```bash
CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"
skill_dir="$CODEX_HOME/skills/orca-team-lead"
git -C "$skill_dir" pull --ff-only
git -C "$skill_dir" rev-parse HEAD
```

如果 `pull --ff-only` 因本地修改或分叉而失败，先对安装目录执行 `git status` 和 `git diff`，不要直接执行 `reset` 或 `clean`。

## 验证安装

### Windows（PowerShell）

```powershell
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$skillDir = Join-Path $codexHome "skills\orca-team-lead"
Test-Path (Join-Path $skillDir "SKILL.md")
git -C $skillDir status --short --branch
git -C $skillDir rev-parse HEAD
git -C $skillDir ls-remote origin refs/heads/main
```

### macOS（Terminal）

```bash
CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"
skill_dir="$CODEX_HOME/skills/orca-team-lead"
test -f "$skill_dir/SKILL.md"
git -C "$skill_dir" status --short --branch
git -C "$skill_dir" rev-parse HEAD
git -C "$skill_dir" ls-remote origin refs/heads/main
```

本地 `rev-parse HEAD` 应与远程 `refs/heads/main` 的 SHA 一致，工作区应无未提交改动。

## 使用示例

### 首次就位

```text
请使用 $orca-team-lead 担任 ORCA 队长，先就位待命，等我下令。
```

预期只回复：

```text
队长已就位，当前待命。发送「招募」可生成队员入队提示词，也可以直接告诉我本轮要做什么。
```

### 招募队员

```text
招募
```

队长会核实当前工作树、自身信箱与 ORCA 命令，只输出一份可复制的成员入队提示词，不创建成员、不派任务。提示词包含原生 ORCA 地址与外部终端桥两个入口。外部 Agent 仅在用户明确授权创建专属普通终端后使用桥，参见 [外部终端桥协议](references/terminal-bridge.md)。

### 明确授权开发

```text
请团队完成登录接口的错误处理修复。只改 src/auth 和对应测试，要求通过单元测试与回归测试，完成后做独立审查和验收。
```

队长会记录授权边界、固定本轮名单、拆解并派发任务，监督进度，安排独立审查、修复和验收；完成后全员恢复待命。

### 全员待命

```text
全员待命
```

队长立即关闭派单，向已确认成员发送 `[HOLD]`，保留现有改动，不回滚，并报告已确认待命、未回复和联系失败的成员。

### 会话中断后恢复

```text
继续上一轮登录错误处理修复，只恢复尚未验收的任务。
```

队长会先核对用户原始授权、暂停/取消记录、本轮看板、成员实际状态、Git 改动和验证证据；确认一致后才恢复原范围内未完成工作，否则继续待命并说明缺项。

更完整的触发流程和协议示例见 [`examples/usage.md`](examples/usage.md)。

## 持久化任务看板

- 待命、招募和注册期间不创建、不读取历史看板找任务。
- 用户授权工程目标后，优先使用 ORCA 原生 Run/Task 记录作为持久化台账；它只保存状态，不自动启动或接管成员。
- 原生记录不可用时，使用项目外的用户级看板文件。默认不写入项目、不提交 Git。
- 看板区分发信成功、已确认送达、已认领、已开工、已完成和已验收，并保存任务依赖、写入范围、验证和审查证据。
- 中断恢复以用户原始授权和实际证据为准，旧看板、旧信件、`ready` 任务或空闲成员都不能单独触发开工。

详细字段、存储位置、原子更新和恢复清单见 [`references/task-board.md`](references/task-board.md)。

## 安全与隐私

- 仓库内的 Skill、元数据和示例不包含个人路径、邮箱地址、账号凭证、令牌、配对码或其他敏感数据。
- 实际招募提示词在运行时由队长根据已核实的 ORCA 身份生成；不要把包含真实信箱地址的生成结果提交到公共仓库。
- 不保存或打印密钥、配对码、认证头、无关会话正文。用户级看板应仅对当前用户可读。
- Skill 使用 `allow_implicit_invocation: false`，只应在用户明确调用 `$orca-team-lead` 或指定当前会话担任 ORCA 队长时启用。
