# GitHub 每周热门项目

每周日北京时间 **09:00** 自动抓取 GitHub Trending 本周榜，整理成中文 Markdown 简报（Top 10、语言分布、值得关注的 3 个项目、本周技术趋势观察），并发布为本仓库的 GitHub Issue。

这个定时任务运行在 **GitHub Actions 云端**，不需要打开电脑。GitHub Actions 的定时任务可能排队或延迟几分钟，不保证绝对准时。

日榜在另一个仓库：[github-trending-daily](https://github.com/dgimfjvjd/github-trending-daily)，两者互不影响。

## 在哪里看

- 打开本仓库的 **Issues**，查看标题类似 `GitHub 每周热门 · 2026-W52`（ISO 周数）的 Issue。
- Issue 会自动分配给你并带有 `weekly-report` 标签。
- 如果没收到邮件，检查 GitHub 的 **Settings → Notifications**，确认开启了邮箱通知，并将本仓库设为 Watching。

## 手动测试

1. 打开仓库的 **Actions** 页面。
2. 选择 **GitHub 每周热门项目**。
3. 点击 **Run workflow**。
4. 等待几十秒后到 **Issues** 查看本周简报。

同一周重复运行会更新本周已有 Issue，不会重复创建。

## 调整执行时间

编辑 `.github/workflows/weekly.yml` 中的 cron。GitHub Actions 使用 **UTC 时间**：

- 每周日北京时间 09:00 = UTC 01:00 → `0 1 * * 0`

## 本地运行

只需要 Python 3.10+，不依赖第三方 Python 包：

```bash
python3 scripts/trending_report.py --period weekly --output weekly-report.md
```

也可以用 `--url` 切换数据源（会自动识别 weekly）：

```bash
python3 scripts/trending_report.py --url "https://github.com/trending?since=weekly" --output weekly-report.md
```

## 工作方式

```text
GitHub Actions（每周日 01:00 UTC）
        ↓
scripts/trending_report.py 抓取 GitHub Trending This week
        ↓
生成 weekly-report.md
        ↓
通过 GitHub CLI 创建/更新本周 Issue
```

脚本只使用 Python 标准库；如果 GitHub Trending 无法访问或页面结构发生变化，工作流会失败并在 Actions 中显示错误，不会编造数据。报告中的「本周 +Star」是 GitHub 页面显示的本周新增 Star，不是总 Star，也不要与日榜的当日新增混为一谈。

## 文件说明

- `.github/workflows/weekly.yml`：周榜云端定时任务（每周日北京时间 09:00）。
- `scripts/trending_report.py`：抓取、解析并生成 Markdown 简报。
