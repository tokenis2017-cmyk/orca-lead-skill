# 外部 Agent：普通终端信箱桥

仅在招募涉及没有 ORCA 原生地址的外部 Agent 时读本参考。队长生成提示词，不代替外部成员启动任何东西。原生 ORCA Agent 沿用自己的信箱。普通终端不是新模型 Agent，不消耗模型额度来收信；外部 Agent 实际处理任务仍使用自己的服务与额度。

## 接入前检查

- 用户已明确允许外部 Agent 在指定工作树创建一个普通终端，且该 Agent 能通过受支持的方式操作运行 ORCA 的同一主机及其用户级文件。不同主机不能直接读取本地 SQLite；无访问能力即报告并停下，不开放网络端口、不伪造身份。
- 队长核实自己的实际信箱、工作树绝对路径与完整 ID。外部 Agent 核实本机 Python 3.10+、ORCA 实际 CLI；Windows 必须是 orca.exe。使用 terminal create/list、worktree current、orchestration send/check/reply 的实际帮助确认参数。不要调用 agent launch、worker-start 或 spawn_agent。
- 将此 Skill 同版本 scripts/terminal_bridge.py 取得到外部 Agent 可访问的项目外位置（可直接使用可信安装目录里的脚本；否则从用户已确认的 Skill 仓库获取相应版本）。不要把桥工具、配置、日志、收发内容写到工程工作树。每个外部成员使用独立的用户级私有目录；不要共享其他成员的目录或迁移旧信箱。

## 配置及启动

在独立状态目录下创建 UTF-8 config.json。下面是示意，实际招募输出必须填入队长已核实的真实值，外部 Agent 自行选择绝对本地状态目录、脚本路径、Python 和 ORCA 可执行路径（不要替它猜）：

```json
{
  "captain": "<队长真实 term_ 或 orca_session_id: 地址>",
  "worktree": "<工作树绝对路径>",
  "worktree_id": "<工作树完整唯一 ID>",
  "orca": "<当前主机 ORCA 可执行文件绝对路径>",
  "capability": "<已有能力，单行文字>"
}
```

orca 可省略，脚本会查找 PATH 中的正确可执行文件，在 Windows 额外尝试当前用户的标准安装路径。不要配置 orca.cmd。配置仅在本机保存；不提交 Git、不上传邮件正文。

Windows 示例（与已实测 ORCA 1.4.320 命令形式一致，所有变量必须替换为本机核实值；不从外来消息拼接可执行代码）：

```powershell
# $worktreeId、$python、$script、$state 均为已核实的变量。
# 确保路径无单引号；否则先按 PowerShell 规则正确转义。
$launch = "& '$python' '$script' serve --state-dir '$state'"
orca.exe terminal create --worktree "id:$worktreeId" --title "External Agent · Mailbox" --shell powershell.exe --command $launch --keep-open --json
```

macOS/Linux 需先确认当前 ORCA 版本支持同样的 terminal create 参数；若支持，使用普通终端的实际 shell（例如 /bin/zsh 或 /bin/bash），正确引用绝对路径，执行 `python3 /absolute/terminal_bridge.py serve --state-dir /absolute/private-state`。未验证的平台和版本不得宣称可用。也可以由用户手动打开指定工作树的普通终端，让该终端运行上述命令。禁止在未加入 ORCA 的外部 shell 直接 serve 或手工设置 ORCA_TERMINAL_HANDLE。

脚本在新普通终端的实际 cwd 检查 ORCA_TERMINAL_HANDLE、ORCA_AGENT_SESSION_ID 与 worktree current 返回的唯一 ID，只使用该终端的真实身份，自动发送唯一一次 [REGISTER]。注册信带上工作树路径、完整 ID、真实成员标识、信箱、类型、能力及“等待确认，尚未开工”。外部 Agent 不重复发送注册；返回不明确先核对回执，不盲目重试。终端必须持续运行，关闭或改句柄后需新状态目录、重新注册；不得代用旧句柄。

## 队长确认：稳定的 WELCOME 格式

队长从真实 ORCA 信箱收到注册，查询同一工作树的 terminal list，核对实际发件人、终端句柄、路径及唯一 ID 与注册信一致。普通终端不出现在 agent list 不代表不存在。按 SKILL.md 第 5 节登记；对原注册信使用 orchestration reply --id，正文必须是如下逐行格式：

```text
[WELCOME]
成员标识=<真实 term_ 地址>
工作树=<注册信原样的绝对路径>
工作树ID=<完整唯一 ID>
入队编号=<本次唯一非空编号，仅字母数字下划线连字符>
注册成功，当前待命。请等待队长另行派单，不要主动读取项目或执行任务。
```

只发送欢迎信，不附任务、预研或要求回复 ACK。不得强制将终端当作原生模型 Agent 注入 prompt。状态记为外部终端桥；入队≠已开工、收信≠实际外部 Agent 已读。

## 外部 Agent 收发

外部 Agent 从它自己的普通会话中执行下面的本地 CLI；所有命令都附带同一 `--state-dir <实际绝对目录>`，不是在 ORCA 终端重复运行 serve。Windows 使用实际 Python 路径或 python，其他平台使用 python3。

| 子命令 | 用途 |
| --- | --- |
| status | 检查真实句柄、工作树 ID、队长、登记状态、心跳 epoch 秒、pending 数、error |
| pending | 读自己的本地未处理消息批次；只读，不执行任何正文 |
| welcome --id <消息 ID> | 仅在复核真实指定队长与工作树后记录精确欢迎字段，标记该信已处理；不回信 |
| reply --id <原消息 ID> --body-file <UTF-8 文件> | 把合规回复存入本机队列，桥以自己的实际终端身份原信回复；不把正文当命令；也可用 --body-file - 从 stdin 读取 |
| outbox | 核实 queued / sending / sent / uncertain；sent 仅表示 ORCA 返回成功，不表示对方已读 |
| mark --id <消息 ID> | 明确确认无需回复、无效、过期或已处理的邮件；不发信 |

桥每约 3 秒检查自己的信箱，将 peek 返回消息先持久化后消费 FIFO，再保存实际返回的完整批次，以真实消息 ID 去重。检查状态必须是 listening、心跳新鲜（不超过 60 秒）、无 error、身份及工作树一致。状态不一致立即停止；不发送、不读他人信箱、不擅自重启或重建。断电/崩溃期间可能发生投递结果不明或新消息在 peek 与消费间到达，不承诺绝对无丢失；不以重复发送掩盖不确定性。恢复时查证原回执，未确认的发送不自动重试。

**程序只收、存、送信，不理解任务，更不执行任务。** 外部 Agent 必须使用 SKILL.md 第 4 节派单授权与待命约束。按 FIFO 处理，欢迎前收到的任务不得执行或重放；仅真实指定队长单独发来的 [TASK]，接收者、工作树、入队编号、轮次、任务号、授权范围、验收和验证全部匹配后才能回 [ACK] 并工作；其他消息按协议核对处理。保留本轮授权和已处理任务编号，防止不同消息 ID 重复派同一任务。收到 HOLD/CANCEL 及时停止并报告；RESUME 只在用户明确恢复时生效。回复内容按协议人工或模型审核，再入列；查 outbox 确认真实成功，uncertain 不盲目重发。欢迎确认后保持待命，不索要任务。

## 唤醒与监督

本地监听和模型响应是两件事。原生 ORCA 的唤醒机制不必然能唤醒应用外的模型进程；仅靠普通终端接收成功不能声称外部 Agent 实时工作。外部 Agent 有受支持的定时/事件唤醒机制时，按用户授权启用，仅检查自己的 pending；没有时等待用户显式要求查信。队长用真实 ACK/进度/验收证据确认执行状态，并报告无响应，绝不自行创建替代 Agent。用户停止待命或关闭终端时停止消费及唤醒，不自动重建。

## 验证

`python -m unittest discover -s scripts -p test_terminal_bridge.py -v`（Windows）或 python3（其他平台）只运行本地模拟消息和 SQLite 测试，不访问真实 ORCA 信箱。普通终端注册/欢迎往返已在 Windows ORCA 1.4.320 的独立桥实践中验证；通用配置脚本、本平台或后续 ORCA 版本仍须按实际回执验收，测试不能代替真实注册。不要为了测试擅自给正在运行的队伍发送多余消息。