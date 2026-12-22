# 持久化任务看板与中断恢复

本参考仅在用户已明确授权工程目标、明确要求查看/更新看板，或用户明确要求恢复中断会话或询问本轮状态时读取。它不能替代用户授权。

## 授权边界

- 首次加载、招募、队员注册和普通待命期间，不创建、不读取历史看板找任务。
- 只有用户明确交办开发、修复、测试、审查或集成目标后，才创建本轮看板；用户只问成员状态时只查实际状态，不借机建立任务。
- 暂停、全员待命或收工时可以更新本轮状态和证据，但不得创建新任务或把任务改为可派发状态。
- 旧看板、旧信件、`ready` 任务和空闲成员都不能自行触发开工。

## 存储优先级

### 1. 首选：ORCA 原生 Run/Task 记录

用户授权本轮工程工作后，先用当前平台的 ORCA CLI 核对帮助，再把 Run/Task 当作队长侧持久化台账。Run/Task 只记录协调状态，不自动创建或启动成员。

可参考以下流程，实际参数以当前版本 `--help` 为准：

```text
orca orchestration run-current --json
orca orchestration run-create --objective "<本轮用户目标与阶段>" --json
orca orchestration task-create --spec-file "<任务说明文件>" --task-title "<标题>" --deps "<依赖数组>" --json
orca orchestration task-list --run "<run_id>" --full --json
orca orchestration task-update --id "<task_id>" --status "<状态>" --result "<证据或结论>" --json
orca orchestration run-show --id "<run_id>" --json
```

- Windows 使用 `orca.exe`；其他系统使用 `orca`。命令执行前先核对 `--help`。
- `task-update` 的状态值通常为 `pending`、`ready`、`dispatched`、`completed`、`failed`、`blocked`。若使用自定义看板，可记录更细的 `sent`、`delivered`、`acked`、`working`、`review`、`fix`、`approved` 等阶段。
- 把用户原始授权、范围、禁止事项、验收标准、成员身份和写入范围写入任务说明或结果，避免只存一句标题。
- 不调用 `worker-start`、`agent launch`、`worktree create`、`dispatch --inject` 等方式创建成员或注入终端。向手动成员派单仍按 `SKILL.md` 的派单检查和 ORCA 信箱协议执行。
- `task-list --ready` 只用于核对状态，不能触发派单。每张派单仍须重新通过用户授权、本轮名单、依赖、写入冲突和去重检查。
- 会话中断后不要自动扫描 `run-list` 选择“最近一轮”。只有用户明确要求恢复并确认轮次后，才用已知 Run ID 调用 `run-show`；需要重新绑定协调者时才使用 `run-use`。
- 优先使用只读的 `run-show`。若当前 CLI 的 `task-list` 要求先绑定 Run，只有在用户明确要求恢复并确认该 Run ID 后才使用 `run-use --id <run_id>`；只读状态查询不要擅自切换当前绑定。
- 结果不明确时，先查 `orca orchestration request-show --request <id> --json`、Run 记录和实际信箱回执，不盲目重发。

### 2. 兜底：项目外用户级看板文件

当前 ORCA 版本不支持所需 Run/Task 能力，或当前身份无法持久化原生记录时，可在用户明确授权本轮工程工作后，把本轮看板保存到项目外的用户级目录：

- Windows：`%LOCALAPPDATA%\orca-lead\boards\`
- macOS：`~/Library/Application Support/orca-lead/boards/`
- Linux：`${XDG_STATE_HOME:-$HOME/.local/state}/orca-lead/boards/`
- 如用户明确指定其他位置，按用户位置执行。

文件名使用工作树唯一标识的 SHA-256 摘要，例如 `<worktree-id-sha256>.json`，不要把原始绝对路径直接放进文件名。用户已明确授权本轮工程工作，或明确要求建立、查看、更新看板时即可使用；不要求为每次状态更新单独再问一次。默认不写入项目、不提交看板。

写入要求：

- 先写同目录临时文件，再原子替换目标文件；不要直接截断旧文件。
- 状态变化时立即更新，记录 UTC 时间；POSIX 系统目录权限设为 `700`、文件设为 `600`，Windows 保持仅当前用户可访问。
- 不保存密钥、令牌、配对码、认证头、密码、无关信箱正文或项目敏感源码。
- 若原生 Run/Task 与本地兜底记录同时存在，任一处显示暂停、取消或冲突时，先核对用户原始授权和实际证据；无法确认就保持待命。

## 最小看板结构

字段可按本轮需要增减，但以下信息不能缺失：

```json
{
  "schema_version": 1,
  "worktree_id": "<ORCA 工作树唯一标识>",
  "run_id": null,
  "round_id": "<本轮编号>",
  "status": "active",
  "authorization": {
    "user_quote": "<用户授权原话>",
    "stage": "<允许阶段>",
    "deliverables": ["<交付物>"],
    "acceptance": ["<验收标准>"],
    "prohibitions": ["<禁止事项>"],
    "stop_conditions": ["<停止条件>"],
    "paused": false,
    "cancel_reason": null
  },
  "members": [
    {
      "member_id": "<稳定成员标识>",
      "entry_id": "<入队编号>",
      "mailbox": "<已核实信箱>",
      "worktree_id": "<工作树唯一标识>",
      "in_round": true,
      "status": "confirmed",
      "last_evidence": "<消息 ID、回执或实际状态>"
    }
  ],
  "tasks": [
    {
      "task_id": "<任务编号>",
      "title": "<任务标题>",
      "owner_member_id": "<成员标识>",
      "status": "pending",
      "depends_on": [],
      "write_scope": ["<允许修改的路径或范围>"],
      "acceptance": ["<任务验收标准>"],
      "verification": ["<必跑测试或只读验证>"],
      "evidence": [],
      "review": {
        "independent": false,
        "reviewer": null,
        "result": null
      },
      "fix_round": 0,
      "updated_at": "<UTC ISO-8601>"
    }
  ],
  "events": [
    {
      "at": "<UTC ISO-8601>",
      "type": "authorization",
      "task_id": null,
      "member_id": null,
      "evidence": "<用户原话或回执>"
    }
  ],
  "updated_at": "<UTC ISO-8601>"
}
```

`status` 建议使用 `active`、`hold`、`completed`、`cancelled`。`run_id` 在原生 Run 可用时填写实际 Run ID，无原生 Run 时保持 `null`。成员和任务应保留细粒度证据，不要用单一“已发”掩盖未确认的投递。

## 状态与证据

至少记录以下事件：

- `authorization`：用户原始授权原话、阶段、交付物、验收、禁止事项和停止条件。
- `member_confirmed`：身份、信箱、工作树和入队编号。
- `task_created`、`task_sent`、`task_ack`、`task_started`：分别记录创建、发信回执、成员认领和实际开工证据。
- `progress`、`blocked`：记录成员回报、依赖、冲突和队长处理。
- `done`、`review`、`fix`、`approved`：记录提交结果、独立审查、返修和验收证据。
- `hold`、`resume`、`cancel`：记录用户指令、通知对象、确认待命/未回复/联系失败状态。
- `closed`：目标完成或本轮关闭。

必须保持以下区分：

- 发信成功不等于对方已读，更不等于已认领或开工。
- 成员 `[ACK]` 不等于已经实际修改文件；开工要有实际进展或等价证据。
- 成员 `[DONE]` 不等于已验收；独立审查和验收要记录审查人、结论与证据。
- 同一文件同时只能有一个写入者。释放写入权前先确认原负责人已停止写入或已验收。

## 中断恢复清单

只有用户明确要求继续/恢复或明确询问本轮状态时，才读取相关看板。按以下顺序核对：

1. **当前授权**：找到用户本次恢复指令和本轮原始授权原话，确认目标、阶段、范围和停止条件；没有明确恢复指令就只报告状态或待命。
2. **工作树与身份**：确认当前 ORCA 工作树唯一标识、队长身份和信箱与看板一致；工作树或身份变化时不要继承旧任务。
3. **暂停与取消**：检查 `hold`、`resume`、`cancel`、全员待命记录。处于暂停状态时，除非用户明确下令恢复，否则不派单、不发送 `[RESUME]`。
4. **看板一致性**：优先用已知 Run ID 查只读的 `run-show`，或读取对应本地看板；对照实际信箱回执和请求编号。若当前 CLI 的 `task-list` 要求先绑定 Run，只有在用户明确要求恢复并确认该 Run ID 后才使用 `run-use --id <run_id>`，不要为只读查询擅自切换绑定。若记录缺失、损坏或相互冲突，标出冲突并保持待命。
5. **成员实际状态**：核验成员当前信箱、工作树、是否仍写入、是否已停下或更换会话；不要只凭旧看板、空闲标签或列表顺序判断。
6. **项目与交付证据**：检查 Git diff、实际文件、测试结果、独立审查和未验证项，识别已完成、进行中和未开始的工作，避免重复派发或覆盖他人改动。
7. **恢复决策**：只有以上关键事实一致，才恢复原范围内未完成工作。无法确认、范围已变化、出现新冲突或成员状态不明时，保持待命并向用户说明具体缺项。

恢复后先更新看板和任务状态，再按原授权继续。不得因 `task-list --ready`、旧看板中的未完成任务或空闲成员自动开工。

## 关闭本轮

- 目标完成后，把本轮状态标为 `completed`，记录最终验收证据，关闭本轮授权并释放已确认可释放的写入权，队长和成员恢复待命。
- 收到「全员待命」、暂停或取消时，把状态更新为 `hold` 或 `cancelled`，向已确认成员发送相应通知并记录已确认待命、未回复和联系失败者；保留已有改动和看板，不删除证据。
- 不把未获授权的后续建议写成本轮待派任务；需要用户明确决定后另开一轮。
