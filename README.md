# All-in-Project 2.0

让简单修改走短流程，复杂功能按原始需求逐项验收。适用于一个人维护项目、单仓多人协作和需要跨会话继续的开发任务。只做评估时不改项目；获得实施授权后，在约定范围内推进。**通过验收不等于获准合并或上线。**

[下载 2.0.0 安装包](https://github.com/shuaimouls/all-in-project-skill-lite/raw/refs/heads/main/dist/all-in-project-2.0.0.zip) · [技能入口](SKILL.md) · [运行时手册](references/runtime.md) · [1.7.0 历史快照](https://github.com/shuaimouls/all-in-project-skill-lite/tree/cac1e1d3820f353a579489bbf86417af743ee76c)

## 安装与升级

推荐使用上方 **安装包**，解压后把整个 `all-in-project/` 文件夹放到宿主使用的技能目录。保留 `SKILL.md`、`references/`、`templates/` 和 `scripts/` 的相对位置。已有同名目录时先比较差异，不覆盖本地改动。

|宿主|常用个人技能目录|
|---|---|
|Hermes|`~/.hermes/skills/all-in-project/`（自定义 profile 以实际技能目录为准）|
|Claude Code|`~/.claude/skills/all-in-project/`|
|Codex|`~/.agents/skills/all-in-project/`|

仓库名仍为 `all-in-project-skill-lite`，新版技能名为 **`all-in-project`**。原 1.x 的备忘录、需求与架构、进度和 vault 不需要批量改名。1.x 参考文档保留原路径以兼容旧链接，2.0 仅按新版入口列出的路径使用。安装包只包含 2.0 文件；仓库入口额外附有公开配置说明。

安装包 SHA-256：`7a361f30e57347679fdc4fec8d0b4f671f2eb5d23a9139b0132f78181d9632cb`

## 直接使用

在支持斜杠命令的宿主中使用 `/all-in-project`；也可以用自然语言指定 AIP 2.0。

|示例|路径|
|---|---|
|只看报错原因，先不要修改。|[只读评估](references/audit.md)|
|改一下按钮文字，行为不变。|[Quick](references/quick.md)|
|修复导出空表时报错，补回归。|[Standard](references/standard.md)|
|导出只包含当前筛选的订单，无权用户不能读取。|[Feature](references/change.md)|
|按已确认的目标拆分多模块工作，检查依赖，最后联调。|[Complex](references/goal.md)|
|上次中断了，先核实已完成的部分。|[断点恢复](references/resume.md)|

风险与改动量分开判断。一行计费公式也要检查行为边界；纯文案改动不需要先写整套方案。

## 可选的本地助手

只使用文字工作流无需额外依赖。脚本使用 Python 3.11+ 标准库；状态操作需要 Git、POSIX 和可信、干净且已有提交的工作树。以下示例只给建议，不执行派工：

```sh
python3 -B scripts/aip.py --version
python3 -B scripts/aip.py route '只评估退款需求，不改代码'
python3 -B scripts/aip.py plan templates/goal.json --done api --done ui
```

`check` 不是沙箱，只运行操作者明确指定的受信命令。程序不能证明审查者身份，也不能判断断言是否充分；即使命令退出 0，缺少逐项观察仍不能完成。参见 [操作说明](references/runtime.md)、[变更模板](templates/change.md) 和 [宿主适配](references/adapters.md)。

## 验证范围

2.0.0 在 Python 3.11 与 3.14 下分别通过同一套 32 项测试；52 条离线路由回放通过。已用临时 Git 仓验证越界、缺证、断点恢复、完成及快照失效，已验证 Hermes 装载。其他宿主仅提供适配说明。离线路由结果不等于模型触发率或 Token 节省率。
