# 依赖、交接与恢复

从 [五节点周会计划](week-plan.json) 开始。每项沿用单批任务的 worker、title、brief、accept、inputs 和 outputs，另有以下字段。

| 字段 | 含义 |
|---|---|
| id | 小写英文字母开头，后接小写字母、数字、下划线或连字符。运行中用于定位和补跑 |
| needs | 等待所有列出的前置任务。每路完整回复复制给下游，提示中附每份回复不超过 1600 字符的摘录 |
| take | 按上游 id 选择其 outputs 中的文件。例：`"take": {"stats": ["counts.csv"]}`。对应源节点须列在 needs 中 |
| review | true 时，收到回执后等待 Codex 核对并记录依据，才允许下游使用。默认 false 时下游收到“已回执”标签，最终业务验收由 Codex 完成 |

输入源路径相对原计划文件或为绝对路径。启动时保存输入快照。每次尝试在 `jobs/<id>/try-N/workspace/` 工作，可见 `inputs/`、约定的 `upstream/<id>/` 证据和本任务的 `artifacts/` 输出目录。所有节点都使用已有桌面运行入口和相应工具权限。只给下游声明它需要且获准接收的来源。

```powershell
# 新建一次工作流；示例文件可直接作为计划
python -B <技能目录>/scripts/workflow.py start <技能目录>/references/week-plan.json work/week

# 恢复同一次运行，已返回的任务会被复用
python -B <技能目录>/scripts/workflow.py resume work/week

# Codex 对照原始记录复算后，记录依据并继续派发依赖任务
python -B <技能目录>/scripts/workflow.py resume work/week --accept counts --note "对照原始周报复算，5+1+2=8，按时完成率为5/8。"

# 确认账号恢复且前次没有交付后，仅重试指定节点
python -B <技能目录>/scripts/workflow.py resume work/week --retry rates --note "已核对首次调用停在认证环节，当前账户已恢复。"
```

两种命令均支持 `--timeout 秒数`，默认每次调用 900 秒。退出码 0 表示所有节点都已返回或经复核放行，2 表示仍有待复核、受阻或等待依赖的任务，1 表示命令或运行数据错误。正常登录、验收的交互由相应主体完成。若已有交付件被修改，先查明原因；需采用新版本时，新建计划显式引用经核实的文件。

同一目录一次只运行一个协调器。尝试号在派单前持久化。协调器意外中断后，已派发但未落盘最终回执的任务标记为“中断待核对”。显式补跑会创建新的 try 目录并保存上次记录。该机制用于避免不明状态下自动重复调用；第三方服务内的已提交操作仍需查核。

看板用于跟踪每端状态。`evidence.md` 按计划顺序列出回复和交付件，即使多个分支返回顺序不同，证据索引也可稳定对照。运行期间可直接在本地打开看板；暂停后续跑可刷新已打开的页面。
