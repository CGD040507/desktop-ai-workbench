# 本地运行约定

需要 Python 3.10+。调度脚本仅使用标准库。工作台通过产品的非交互入口新建独立任务，现有桌面聊天的历史、账户和插件可用性需要分别验证。

## 找到入口

- **Antigravity** 使用 Google 官方 `agy`，要支持 `--input-format stream-json`。在 PATH、Windows 默认目录或环境变量 `WORKBENCH_AGY` 指定的位置查找。首次授权使用官方 CLI 的登录流程。[安装与登录](https://antigravity.google/docs/cli/tutorial/) · [无头模式](https://antigravity.google/docs/cli/headless/)
- **DeepSeek Harness** 使用桌面自带的 `resources/runtime/cli/bin/dsh.cmd headless -` 或 PATH 中的 `dsh`。可设置 `WORKBENCH_DSH_ROOT` 指向安装根目录。模型路由提示 `MISSING_CREDENTIAL` 时，在 Harness 的模型设置中配置该路由，或在启动调度器的环境中配置相应凭据。[官方桌面端](https://github.com/deepseek-ai/deepseek-harness/tree/master/apps/desktop)
- **WorkBuddy** 使用桌面发行包内的 `codebuddy-lite-wb.mjs` 和 PATH 中的 Node.js。已适配 Windows 5.12.3 的目录布局，可设置 `WORKBENCH_WB_ROOT` 指向含 `versions` 的安装根目录。客户端升级后先运行 doctor，再做最小试调。收到登录提示时按该入口提示完成账号授权。如果桌面端已登录而无头入口仍要求登录，应分别验证两端。文件和连接器能力以当前任务实际获准的工具为准。[腾讯无头模式文档](https://www.codebuddy.cn/docs/cli/headless)

doctor 仅检查入口文件。验证模型访问需一次最小实际任务。沿用每端现有的工具权限。原始 stdout/stderr 留在本地批次目录，面向他人的交付物仅收录任务相关结果。

## 创建一个批次

下面的计划可直接运行，三端只需返回文字。保存为 UTF-8 的 `plan.json`。

```json
{
  "goal": "为项目周会准备一页复盘",
  "tasks": [
    {
      "worker": "antigravity",
      "title": "定义进度数据的校验方法",
      "brief": "本周计划 8 项，按时完成 5 项，延期完成 1 项，未完成 2 项。给出两个可执行的数据一致性断言。",
      "accept": "明确等式和期望值。"
    },
    {
      "worker": "deepseek",
      "title": "独立核对完成率",
      "brief": "本周计划 8 项，按时完成 5 项，延期完成 1 项，未完成 2 项。计算完成率和按时完成率。",
      "accept": "给出两个分子、分母和百分比。"
    },
    {
      "worker": "workbuddy",
      "title": "起草周会简报",
      "brief": "本周计划 8 项，按时完成 5 项，延期完成 1 项，未完成 2 项。给项目负责人写一段简报，列出需追问的问题。",
      "accept": "正文不超过 150 字，区分事实与待追问原因。"
    }
  ]
}
```

每项可加 `"inputs": ["../data/week.csv"]` 和 `"outputs": ["review.xlsx"]`。输入路径相对计划文件或使用绝对路径，复制至该端的 `workspace/inputs/`。输出限该端 `workspace/artifacts/` 下的普通文件名。验收条件写明内容要求。较大的源码树可由 Codex 先整理相关文件或归档，再明确解包和测试方式。

```powershell
python -B <技能目录>/scripts/bench.py doctor
python -B <技能目录>/scripts/bench.py run plan.json work/wave-01 --timeout 900
```

运行期间可查看批次根目录下的 `board.html` 或读取 `status.json`。脚本退出码 0 表示各分支均有可复核的回执，2 表示有分支需处理，1 表示计划或执行环境出错。每个 worker 每批最多出现一次；后续批次可以只含一路。每批使用新目录，避免覆盖旧证据。手动从桌面转交的回复单独记录来源。

## 设计参考

2026-12-08 查阅的目录快照中，Superpowers 的并行派单技能约 25.86 万次安装，完成前验证技能约 30.65 万次安装，二者所属仓库约 33.44 万 GitHub stars。指标分别对应单项安装和仓库收藏。本工作台采用其独立拆分与完成前复核思路，并为三种桌面运行入口新增派单、回执校验、分支状态和部分失败处理。[并行派单](https://skills.sh/obra/superpowers/dispatching-parallel-agents) · [完成前验证](https://skills.sh/obra/superpowers/verification-before-completion)
