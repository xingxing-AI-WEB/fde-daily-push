# FDE 每日简报

一个不需要服务器、不需要数据库的云端定时项目：

- 每天北京时间 **07:00** 由 GitHub Actions 触发；
- 调用 **硅基流动（SiliconFlow）** OpenAI 兼容接口，默认模型 `Qwen/Qwen2.5-7B-Instruct`；
- 生成一篇 **900–1200 字**、固定三块结构的 FDE 每日简报；
- 通过 **ntfy** 推送到手机。电脑关机不影响，手机联网即可收到通知。

> 依赖 GitHub Actions、硅基流动和 ntfy.sh 三个云服务。GitHub Actions 的定时任务可能延迟几分钟到几十分钟；硅基流动和 ntfy 都有免费额度/频率限制，以各自控制台为准。

> 历史说明：本项目最初使用 GitHub Models。由于其推理端点曾返回纯文本 `OK`，导致 JSON 解析失败，现已改用硅基流动；workflow 中不再需要 `models: read`。

## 文件

| 文件 | 作用 |
| --- | --- |
| [`main.py`](main.py) | 生成简报、检查长度/字节、推送 ntfy |
| [`.github/workflows/daily.yml`](.github/workflows/daily.yml) | 定时触发、安装依赖、运行脚本 |
| [`.gitignore`](.gitignore) | 忽略本地缓存、环境文件和日志 |

## 时间设置

GitHub Actions 的 cron 使用 **UTC**，而 **北京时间 = UTC + 8**（中国没有夏令时）。

当前 cron 是 `0 23 * * *`，即 UTC 23:00，对应 **北京时间次日 07:00**。

| 北京时间 | UTC | cron |
| --- | --- | --- |
| 07:00 | 23:00（前一天） | `0 23 * * *`（当前） |
| 09:00 | 01:00 | `0 1 * * *` |
| 21:00 | 13:00 | `0 13 * * *` |

修改后把 workflow 提交到默认分支（通常是 `main`）。`schedule` 只在默认分支生效。

## 在硅基流动注册并创建 API Key

1. 打开硅基流动控制台并注册/登录：<https://cloud.siliconflow.cn/>。
2. 按页面提示完成账号初始化；进入 **API 密钥**（不同版本页面可能叫“密钥管理”）。
3. 新建一个 API Key，立即复制并妥善保存；页面通常只展示一次。
4. 打开 **模型广场/模型列表**，确认 `Qwen/Qwen2.5-7B-Instruct` 当前可用以及是否在免费额度内。模型供给和免费政策可能变化，以控制台实际显示为准。
5. 本项目的 API 地址是 `https://api.siliconflow.cn/v1/chat/completions`，认证方式是 `Authorization: Bearer <SILICONFLOW_API_KEY>`。

## 配置 GitHub Secrets

1. 打开仓库 **Settings → Secrets and variables → Actions**。
2. 新增 **New repository secret**：Name 填 `SILICONFLOW_API_KEY`，Value 填硅基流动 API Key。
3. 确认 Secret 列表中已有 `NTFY_TOPIC`，Value 只填 topic 名字，不要填 `https://ntfy.sh/...`。
4. 不需要配置 `GITHUB_TOKEN`，也不需要 `models: read`。workflow 只保留 `contents: read` 供 checkout 使用。
5. 确认仓库是公开的；如果改为私有仓库，Actions 会消耗私有仓库的免费额度/计费分钟数。

## 修改模型

默认模型在 [`main.py`](main.py) 顶部：

```python
DEFAULT_MODEL = "Qwen/Qwen2.5-7B-Instruct"
MODEL = os.environ.get("LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
```

- **直接改默认值**：把 `DEFAULT_MODEL` 改成硅基流动模型列表中的另一个模型 ID。
- **用环境变量临时覆盖**：设置 `LLM_MODEL`，代码会优先使用它。要在 Actions 里使用，可在 workflow 的 `env:` 中自行增加 `LLM_MODEL: ...`；它不是 Secret。

模型名称必须和硅基流动控制台中的实际 ID 一致，大小写敏感。切换前建议先手动运行一次，检查日志中的模型和响应。

## 简报结构

脚本通过提示词固定要求以下三块，顺序不能变：

1. **产品分享**：每天按日期轮换一个领域（电商、社交内容、本地生活、SaaS/企业服务、AI 应用、金融科技、教育、游戏、硬件、开发者工具、物流供应链、文娱），讲清：
   - 产品是什么、解决谁的什么痛点；
   - 3–5 个关键演变节点；
   - 业务架构：怎么转起来、收入/成本、关键闭环；
   - 技术架构：客户端/后端、数据、基础设施、算法/AI，并标注【公开事实】/【合理推断】/【待核实】；
   - 营销：冷启动、增长、留存、商业化。
2. **技术分享**：技术干货（生活类比 + 一句话结论）、一个 GitHub 开源项目、一个团队/个人的 AI 工作流案例。
3. **AI 圈新闻**：2 条大模型 / AI Agent / AI 应用动态，每条写清“发生了什么、为什么重要、对 FDE 或普通使用者意味着什么”。

限制：

- 正文目标 **900–1200 字**；脚本会在超过 1200 字时截断，低于 900 字时在日志里警告。
- 不能联网，AI 新闻会标注“基于已有公开常识，最新数据待核实”；不要把它当成实时新闻。
- 不编造具体日期、版本号、链接、融资额、营收、用户数、star 数或内部决策；不确定写“待核实”。
- ntfy 单条正文上限为 4096 字节；脚本以 4000 字节为阈值，超过会自动拆成多条发送。

## 手机安装 ntfy 并订阅

1. 在手机安装 **ntfy**（iOS、Android，或电脑端），也可使用 `https://ntfy.sh` 网页版。
2. 生成一个**难猜的 topic**，不要用 `fde`、`daily` 这种容易猜到的名字。例如运行 `openssl rand -hex 12`，前面加 `fde-`。
3. 打开 ntfy App → 点 `+` / 添加订阅 → 输入与 GitHub Secret 完全一致的 topic（区分大小写）。
4. 首次推送时允许通知权限。Android 如果锁屏收不到，尝试把 ntfy 排除出省电优化；iOS 保持后台刷新和通知开启。
5. 联调时可以先用另一台设备发一条测试消息，把 `YOUR_TOPIC` 换成实际值：

```bash
curl -H "Title: ntfy test" -d "hello" https://ntfy.sh/YOUR_TOPIC
```

## 手动测试一次

1. 打开仓库的 **Actions** 标签页。
2. 左侧选择 **Daily FDE Digest**。
3. 点 **Run workflow** → 选择 `main` 分支 → 再点 **Run workflow**。
4. 刷新页面，点进这次运行，打开 **Generate and push digest** 步骤。
5. 预期在日志中看到：开始时间、今日轮换领域、模型名、简报长度（字数和字节数）、ntfy 推送成功，最后一行是 **推送完成**。
6. 手机应收到标题为“FDE 每日简报”的通知；如果正文超过 4000 字节，会拆成多条，每条标题相同。

如果运行是红色的，展开日志看 HTTP 状态码和响应体，再对照下面的排查表。

## 60 天后被禁用怎么办

GitHub 会在仓库连续 **60 天没有活动**后自动禁用定时工作流。Actions 页面通常会出现提示。

重新启用：

1. 打开 **Actions → Daily FDE Digest**，点 **Enable workflow**（如果有该按钮）。
2. 如果定时仍不恢复，向默认分支提交一次改动（例如修改 README 一个字），或手动运行一次 workflow。
3. 之后等下一次计划时间，并在 Actions 里确认运行记录。

最稳妥的是每 60 天内向默认分支提交一次小改动，而不是只依赖定时任务本身。

## 常见失败排查

| 现象 | 优先检查 |
| --- | --- |
| 日志提示 `环境变量 SILICONFLOW_API_KEY 未设置或为空` | Secret 名称必须正好是 `SILICONFLOW_API_KEY`；确认配置在 **Actions secrets**，且 workflow 的 env 写对 |
| 日志提示 `环境变量 NTFY_TOPIC 未设置或为空` | Secret 名称必须是 `NTFY_TOPIC`；不要填成 Environment secret 或其他名字 |
| 硅基流动返回 `401` | Key 复制错误、已撤销、前后有空格，或用了别的账号的 Key；重新创建后更新 Secret |
| 硅基流动返回 `400` | 模型名称或请求参数不支持；检查 `DEFAULT_MODEL` / `LLM_MODEL` 是否与模型列表一致 |
| 硅基流动返回 `429` | 触发免费额度或频率限制；等待恢复或查看账号额度。不要连续手动重试太多次 |
| 日志显示“返回的不是合法 JSON”，并打印前 500 字符 | 接口可能返回了 HTML、纯文本、代理错误或登录页；先看原始响应，再确认请求地址和账号状态 |
| 日志显示“响应结构异常”或“返回了空内容” | 模型没有按格式返回；看日志里的响应片段，必要时换模型或稍后重试 |
| 日志提示简报少于 900 字 | 模型没有充分展开；仍会推送。可以改提示词或换更稳的模型 |
| 日志提示已截断或拆成多段 | 内容超过 1200 字或 4000 字节；这是保护措施。手机收到多条属正常 |
| ntfy 返回 `400` / `403` | topic 不合法、被保留或需要权限；确认 topic 与手机订阅一致 |
| ntfy 返回 `429` | ntfy.sh 免费服务有频率/每日额度限制，等待恢复或自建 ntfy 服务 |
| 推送成功但手机没通知 | topic 拼错或大小写不同；通知权限未开；App 被省电策略限制；先用测试消息确认 |
| 到点没有运行 | 时区算错、workflow 不在默认分支、60 天被禁用、GitHub Actions 延迟 |
| AI 新闻不够新 | 模型没有联网搜索；提示词要求标注“基于已有公开常识，最新数据待核实”，请自行核实 |

## 安全提醒

- 不要把 API Key、topic 或任何 Secret 写进代码、README、截图、日志或提交历史。
- Secret 只放在 GitHub Actions Secrets 里；API Key 一旦泄露，立即到硅基流动控制台撤销并重新创建。
- **公开仓库的代码和 Actions 日志是公开的**。脚本不打印 Key，并在 ntfy 错误信息中对 topic 做了脱敏；分享日志前仍要检查。
- ntfy.sh 上的 topic 相当于一个“公开信箱地址”：知道 topic 的人都可以订阅和发布。请使用足够随机的 topic；一旦泄露，立即更换 topic，并同步更新 Secret 和手机订阅。
- 不要把公司内部数据、客户信息或未公开材料放进提示词。简报只应基于公开信息。
- 公开仓库使用 GitHub Actions 不消耗私有仓库分钟数，但仍受 GitHub Actions、硅基流动和 ntfy 免费服务的额度/限流约束。
