# 可选核验助手 · AIP 2.0

Python 3.11+、Git、POSIX。脚本在受信技能目录：`scripts/aip.py`，同目录保留 `scripts/aip_policy.py` 与 `scripts/aip_state.py`。只读评估和 Quick 一般无需启用。使用者必须已获相应本地任务授权；程序不会授予权限，也不会代替人工审查或测试设计。

## 从何开始
示例为 POSIX shell。设 `AIP` 为受信脚本绝对路径，`ROOT` 为目标工作树根，`PLAN` 为仓库外的已核实 JSON 合同。不要对未受信仓库运行 Git 或测试；不要把技能目录放在被测仓库的可写范围内。

```sh
python3 -B "$AIP" route '只看报错原因，不要修改'
python3 -B "$AIP" plan "$PLAN"
aip() { python3 -B "$AIP" --repo "$ROOT" --id order-1 "$@"; }
aip init "$PLAN"
# 经授权的实现者在此处修改代码；检查差异及真实工作树。
aip scope
aip status
```

从 `templates/goal.json` 复制并替换为本次合同。最少字段：`goal`、`mode`（Quick、Standard、Feature、Complex）、`risk`（normal/high）、`scope`、`criteria`。scope 只收仓库相对文件或以 `/` 结尾的目录，不接受通配符；AC 是非空 ID→期望映射，不放命令、私密数据或凭据。高风险用 Feature 或 Complex。`route` 是有限关键词提示，不得据此推断授权、降低风险或覆盖人对语义的判断。

`plan` 是只读建议，不执行委派。可多次传 `--done id`、`--active id`，`--spent N` 含重试；按输入顺序、依赖、读写交叉、独占资源、owner、并发上限 limit 和累计预算 budget 取一个可行批次，不保证最优。默认单槽，未设 budget 时按任务数。任务状态仅为调度输入，不是验收凭证。先核实在途写者和每个子任务回执；父级的所有必交成果（含联调）必须写成独立 AC。

## 审查、运行与收敛
从 `status` 的 `data.snapshot` 取当前完整值。审查者必须针对这个候选实际完成审查，在**同一个候选**上记录结论；以下变量和命令仅表示用法，不得照抄为事实。Feature/Complex 要求独立复核；低风险可 `--kind self`。退回用 `--verdict changes` 或 `decision`。

```sh
aip review --snapshot "$REV" --by "$REVIEWER" --kind independent --verdict approve --note "$REVIEW_RECORD"
aip check AC-1 --trusted --timeout 45 -- python3 -B -m unittest tests.test_orders
# 核实断言检查了目标行为。RUN 是 data.receipt.seq，OBS 是实际观察和证据位置。
aip assess AC-1 SATISFIED --snapshot "$REV" --run "$RUN" --note "$OBS"
# 逐项执行。若 AC-2 只有部分实现，明确记录缺口：
aip assess AC-2 PARTIAL --snapshot "$REV" --note "$GAP"
aip converge
# 缺口处理后重新获取有效证据；只在所有 AC 已满足时执行：
aip complete --snapshot "$REV"
```

`check` 只接受 `--` 后显式 argv；操作者必须先检查命令、工作目录、凭据和副作用。**并非沙箱**，子进程继承环境，有权执行真实程序；只在隔离、无生产凭据、无真实外部副作用的受信环境用。不要传入密钥，不启动驻留进程。仅保留程序名、参数摘要、退出码、耗时、合并输出字节数/摘要，不持久化原始输出；把人工核过的结果或去敏报告位置写入 note。命令成功只是进程证据，不能用空测试或无关命令代替需求验证。审查身份与 note 是声明，程序不验证身份或语义。私有状态非防篡改账本。

## 恢复、边界与返回值
- `checkpoint '下一条安全动作'` 保存提示；`resume` 只重算候选和缺口，`checkpoint_stale` 时不能照旧执行；`evidence` 只展示历史，不能当当前结论。先看 `data.pending`，若上个执行者确已结束却遗留 begin，用 `reconcile --stopped --note '核实依据'` 清理中断并重新审查，不要并发重跑。
- `--home`、`--repo`、`--id` 均放在子命令之前。默认状态在 `~/.local/state/all-in-project/<工作树路径摘要>/<id>.json`，仅信任私有目录。需干净、有提交、有分支的完整 Git 工作树。中断后不重建同名目标；范围或 AC 改变时停下重新对齐，不擅自清理。初始化拒绝已有改动时保留现场，另选获批的干净工作区。
- 快照包括基线、分支、HEAD、索引、变动路径、内容和计划。未跟踪文件纳入；Git 忽略的文件、外部依赖和远端不在快照内，涉及它们须另核实。混合暂存、变更的链接/子模块、稀疏索引或分支漂移会阻断。新审查清空候选的已验结论；重跑清空该项旧判定。切勿并发写被测树。账本锁只管同一工具的写者，不锁定其他编辑器。
- 正常命令输出 `{ok, op, data}`。`data.review_valid` 是当前审查是否通过，和 AC 编号无关。只读 `status` 成功不说明已通过，区分 `ready` 和 `completed`；`scope` 越界、`check` 失败或快照改变、`converge`/`complete` 有缺口均非零。命令行语法错误（含缺少显式命令、超时秒数不在 1–3600）退出 2；合同校验失败或业务条件未满足退出 1。`complete` 仅关闭此本地候选，不提交、不合并、不发布。
- 目录授权可覆盖形如 `src/[id]/page.tsx` 的真实文件；`scope` 里的目录表达式禁止通配符，方括号路径按 Git 原名核验。变更类型同时检查基线至 HEAD、HEAD 至索引、索引至工作树及未跟踪路径，已移除或换成普通文件的跟踪链接也会阻断。
