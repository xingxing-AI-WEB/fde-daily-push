# FDE 每日简报

一个不需要服务器、不需要数据库的云端定时项目：

- 每天北京时间 **09:00** 由 GitHub Actions 触发；
- 用内置 `GITHUB_TOKEN` 调用 **GitHub Models**，生成不超过 500 字的简报；
- 通过 **ntfy** 推到手机。电脑关机不影响，手机联网即可收到通知。

> 依赖的是 GitHub Actions 和 ntfy.sh 两个云服务。GitHub Actions 的定时任务不保证精确到整点，可能延迟几分钟到几十分钟。

## 文件

| 文件 | 作用 |
| --- | --- |
| [`main.py`](main.py) | 生成简报并推送，包含错误处理和 500 字限制 |
| [`.github/workflows/daily.yml`](.github/workflows/daily.yml) | 定时触发、安装依赖、运行脚本 |
| [`.gitignore`](.gitignore) | 忽略本地缓存、环境文件和日志 |

## 时间设置（重要）

GitHub Actions 的 cron 使用 **UTC**，而 **北京时间 = UTC + 8**（中国没有夏令时）。

本仓库按“每天 09:00”的目标配置为 `0 1 * * *`。

你原始需求中的 `0 23 * * *` 实际是 **北京时间 07:00**，不是 09:00；两者冲突。若确实要 07:00，把 workflow 里的 cron 改成 `0 23 * * *` 即可。

| 北京时间 | UTC | cron |
| --- | --- | --- |
| 07:00 | 23:00（前一天） | `0 23 * * *` |
| 09:00 | 01:00 | `0 1 * * *`（当前） |
| 21:00 | 13:00 | `0 13 * * *` |

修改后把 workflow 提交到默认分支（通常是 `main`）。`schedule` 只在默认分支生效。

## 手机安装 ntfy 并订阅

1. 在手机安装 **ntfy**（iOS、Android，或电脑端），也可直接使用 `https://ntfy.sh` 网页版。
2. 生成一个**难猜的 topic**，不要用 `fde`、`daily` 这种容易猜到的名字。例如在终端运行 `openssl rand -hex 12`，前面加 `fde-`。
3. 打开 ntfy App → 点 `+` / 添加订阅 → 输入与 GitHub Secret 完全一致的 topic（区分大小写）。
4. 首次推送时允许通知权限。Android 如果锁屏收不到，尝试把 ntfy 排除出省电优化；iOS 保持后台刷新和通知开启。
5. 联调时可以在另一台设备用下面的命令发一条测试消息，把 `<你的topic>` 换成实际值：

```bash
curl -H "Title: ntfy test" -d "hello" https://ntfy.sh/<你的topic>
```

注意：GitHub Secret 里只填 **topic 名字**，不要填 `https://ntfy.sh/...`。`main.py` 也会校验格式，允许字母、数字、下划线和短横线，最长 64 个字符。

## 配置 GitHub Secret

1. 打开仓库 **Settings → Secrets and variables → Actions**。
2. 点 **New repository secret**。
3. Name 填 `NTFY_TOPIC`，Value 只填上一步的 topic 名字。
4. 不用配置 `GITHUB_TOKEN`。它由 Actions 自动注入，且 workflow 已声明 `models: read` 权限；不要创建个人 API Key，也不要把它写进代码。
5. 确认仓库是公开的；如果改为私有仓库，Actions 会消耗私有仓库的免费额度/计费分钟数。

## 手动测试一次

1. 打开仓库的 **Actions** 标签页。
2. 左侧选择 **Daily FDE Digest**。
3. 点 **Run workflow** → 选择 `main` 分支 → 再点 **Run workflow**。
4. 刷新页面，点进这次运行，打开 **Generate and push digest** 步骤。
5. 预期在日志中看到开始时间、调用 GitHub Models、简报正文长度、ntfy 返回成功，最后一行是 **推送完成**；手机应收到标题为“FDE 每日简报”的通知。

如果运行是红色的，展开日志看 HTTP 状态码和响应体，再对照下面的排查表。

## 60 天后被禁用怎么办

GitHub 会在仓库连续 **60 天没有活动**后自动禁用定时工作流。Actions 页面通常会出现提示。

重新启用：

1. 打开 **Actions → Daily FDE Digest**，点 **Enable workflow**（如果有该按钮）。
2. 如果定时仍不恢复，向默认分支提交一次改动（例如修改 README 一个字），或手动运行一次 workflow；提交活动会让仓库重新活跃。
3. 之后等下一次计划时间，并在 Actions 里确认运行记录。

最稳妥的是每 60 天内向默认分支提交一次小改动，而不是只依赖定时任务本身。

## 常见失败排查

| 现象 | 优先检查 |
| --- | --- |
| 日志提示 `环境变量 NTFY_TOPIC 未设置或为空` | Secret 名称必须正好是 `NTFY_TOPIC`；确认配置在 **Actions secrets**，而不是 Environment secret；workflow 的 env 是否写对 |
| `NTFY_TOPIC 格式不正确` | Secret 里填了 `https://ntfy.sh/`、空格或不允许的字符；只保留 topic 名字 |
| GitHub Models 返回 `401` / `403` | 检查 workflow 是否有 `models: read`；确认用的是内置 `GITHUB_TOKEN` 而不是个人 Key；查看响应体，可能是模型访问权限、限流或组织策略 |
| GitHub Models 返回 `404` 或提示模型不存在 | 模型名称不可用。打开 `main.py`，把 `MODEL = "openai/gpt-4o-mini"` 这一行改成 `MODEL = "deepseek/deepseek-r1"`；如果仍不可用，在 GitHub Models 当前模型列表里换一个可用模型 |
| GitHub Models 返回 `429` | 触发免费额度或频率限制，等一段时间再试；可以先用 `workflow_dispatch` 手动验证 |
| ntfy 返回 `400` / `403` | topic 不合法、被保留，或服务端需要权限；确认 topic 与手机订阅完全一致 |
| ntfy 返回 `429` | ntfy.sh 免费服务有频率/每日额度限制，等待额度恢复；长期使用可自建 ntfy 服务 |
| 推送成功但手机没通知 | 手机订阅的 topic 拼错或大小写不同；通知权限未开；App 被系统省电策略限制；确认手机通知测试消息能收到 |
| 到点没有运行 | 时区看错；workflow 不在默认分支；60 天被禁用；GitHub Actions 延迟；检查 Actions 页面是否有运行记录 |
| 简报出现“待核实” | 这是提示词要求：GitHub Models 没有实时联网搜索，无法确认的内容必须标注“待核实”，不要把它当成已核实新闻 |
| 简报被截断 | 模型输出超过 500 字，脚本会按规则截断；可等待下一次生成，或缩短提示词/降低字数目标 |

## 切换模型

`main.py` 顶部只有一行需要改：

```python
MODEL = "openai/gpt-4o-mini"  # 改成 "deepseek/deepseek-r1"
```

如果 GitHub Models 之后下线了这两个模型，把这一行换成你账号当前模型列表中可用的模型名称即可。切换后建议手动运行一次，检查日志中的模型响应。

## 安全提醒

- 不要把 topic、`GITHUB_TOKEN` 或任何个人 API Key 写进代码、README、截图或提交历史。
- Secret 只放在 GitHub 仓库的 Actions Secrets 里；脚本没有把 topic 或 token 打印到日志，并在 ntfy 错误信息中做了 topic 脱敏。
- **公开仓库的代码和 Actions 日志是公开的**。不要把秘密或敏感信息放进日志；公开分享日志前再看一眼。
- ntfy.sh 上的 topic 相当于一个“公开信箱地址”：知道 topic 的人都可以订阅和发布。请使用足够随机的 topic；一旦泄露，立刻更换 topic，并同步更新 Secret 和手机订阅。
- 本项目只生成通用公开信息，不要把公司内部数据、客户信息或未公开材料放进提示词。
- 公开仓库使用 GitHub Actions 不消耗私有仓库分钟数，但仍受 GitHub Models 和 ntfy 免费服务的额度/限流约束。
