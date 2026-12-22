#!/usr/bin/env python3
"""Fetch GitHub Trending (daily or weekly), parse it, and render a Markdown report.

Uses only the Python standard library so it is safe to run on GitHub Actions.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TRENDING_URL = "https://github.com/trending?since=daily"
TRENDING_URLS = {
    "daily": TRENDING_URL,
    "weekly": "https://github.com/trending?since=weekly",
}
# Wording that differs between the daily and weekly reports.
PERIOD_WORDS = {
    "daily": {"period": "今日", "title": "每日", "source": "Today"},
    "weekly": {"period": "本周", "title": "每周", "source": "This week"},
}
SHANGHAI = ZoneInfo("Asia/Shanghai")
WEEKDAYS = "一二三四五六日"

ARTICLE_RE = re.compile(
    r'<article\b[^>]*\bclass="[^"]*\bBox-row\b[^"]*"[^>]*>.*?</article>',
    re.IGNORECASE | re.DOTALL,
)
TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")
NAME_RE = re.compile(
    r'<h2\b[^>]*>.*?<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
DESCRIPTION_RE = re.compile(
    r'<p\b[^>]*\bclass="[^"]*\bcol-9\b[^"]*"[^>]*>(.*?)</p>',
    re.IGNORECASE | re.DOTALL,
)
LANGUAGE_RE = re.compile(
    r'<span\b[^>]*itemprop="programmingLanguage"[^>]*>(.*?)</span>',
    re.IGNORECASE | re.DOTALL,
)
STARS_RE = re.compile(
    r'<a\b[^>]*href="[^"]*/stargazers"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
FORKS_RE = re.compile(
    r'<a\b[^>]*href="[^"]*/forks"[^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
PERIOD_STARS_RE = re.compile(
    r'<span\b[^>]*\bclass="[^"]*float-sm-right[^"]*"[^>]*>(.*?)</span>',
    re.IGNORECASE | re.DOTALL,
)


@dataclass(frozen=True)
class Repo:
    rank: int
    full_name: str
    url: str
    description: str
    language: str
    stars: int
    forks: int
    stars_period: int


def clean_text(value: str) -> str:
    """Turn a small HTML fragment into clean plain text."""
    text = TAG_RE.sub(" ", value or "")
    text = html.unescape(text)
    return SPACE_RE.sub(" ", text).strip()


def parse_count(value: str) -> int:
    """Parse values such as '10,449', '1.2k', or '620 stars today'."""
    text = clean_text(value).lower().replace(",", "")
    if "k" in text:
        match = re.search(r"(\d+(?:\.\d+)?)\s*k", text)
        if match:
            return int(float(match.group(1)) * 1000)
    match = re.search(r"\d+", text)
    return int(match.group(0)) if match else 0


def parse_repositories(page_html: str) -> list[Repo]:
    articles = ARTICLE_RE.findall(page_html)
    if not articles:
        raise ValueError("No GitHub Trending repositories were found in the HTML response.")

    repos: list[Repo] = []
    for index, article in enumerate(articles, start=1):
        name_match = NAME_RE.search(article)
        if not name_match:
            continue

        href = html.unescape(name_match.group(1)).strip()
        full_name = href.strip("/")
        if "/" not in full_name:
            continue

        description_match = DESCRIPTION_RE.search(article)
        language_match = LANGUAGE_RE.search(article)
        stars_match = STARS_RE.search(article)
        forks_match = FORKS_RE.search(article)
        period_match = PERIOD_STARS_RE.search(article)

        description = clean_text(description_match.group(1)) if description_match else ""
        language = clean_text(language_match.group(1)) if language_match else "Unknown"
        stars = parse_count(stars_match.group(1)) if stars_match else 0
        forks = parse_count(forks_match.group(1)) if forks_match else 0
        stars_period = parse_count(period_match.group(1)) if period_match else 0

        repos.append(
            Repo(
                rank=index,
                full_name=full_name,
                url=href if href.startswith("http") else f"https://github.com{href}",
                description=description,
                language=language,
                stars=stars,
                forks=forks,
                stars_period=stars_period,
            )
        )

    if not repos:
        raise ValueError("GitHub Trending HTML was returned, but no repository records could be parsed.")
    return repos


def fetch_html(url: str, attempts: int = 3) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; github-trending-daily/1.0)",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
    }
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            request = Request(url, headers=headers)
            with urlopen(request, timeout=30) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                return response.read().decode(charset, errors="replace")
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(attempt * 2)

    raise RuntimeError(f"Unable to fetch {url} after {attempts} attempts: {last_error}")


def escape_markdown_cell(value: str) -> str:
    value = value.replace("\\", "\\\\").replace("|", "\\|")
    return SPACE_RE.sub(" ", value).strip()


def heat_label(stars_period: int, period: str = "daily") -> str:
    word = PERIOD_WORDS[period]["period"]
    if stars_period >= 1000:
        return f"🔥 {word}爆发"
    if stars_period >= 500:
        return f"📈 {word}高增"
    if stars_period >= 100:
        return f"👀 {word}活跃"
    return "🧰 稳健热门"


def iso_week_label(now: dt.datetime) -> str:
    """ISO week label such as '2026-W52'; correct across year boundaries."""
    iso_year, iso_week, _ = now.astimezone(SHANGHAI).isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def build_report(repos: list[Repo], now: dt.datetime, period: str = "daily") -> str:
    now = now.astimezone(SHANGHAI)
    date_text = now.strftime("%Y-%m-%d")
    time_text = now.strftime("%Y-%m-%d %H:%M")
    weekday = WEEKDAYS[now.weekday()]
    words = PERIOD_WORDS[period]
    word = words["period"]
    weekly = period == "weekly"
    shown = repos[:10] if weekly else repos

    top_gainers = sorted(repos, key=lambda item: item.stars_period, reverse=True)[:3]
    top_gainers_text = "、".join(
        f"[{item.full_name}]({item.url})（+{item.stars_period:,}）" for item in top_gainers
    )

    language_counts = Counter(item.language for item in shown)
    language_text = "、".join(
        f"{language} ×{count}" for language, count in language_counts.most_common()
    )
    fast_growing = sum(1 for item in repos if item.stars_period >= 500)

    if weekly:
        heading = f"# GitHub 每周热门项目 · {iso_week_label(now)}"
        scope_note = (
            f"> `本周 +Star` 是 GitHub 页面显示的本周新增 Star，不是项目总 Star，"
            f"也不要与日榜的当日新增混为一谈；排名为页面当前顺序，数字会继续变化。"
            f"完整周榜共 {len(repos)} 个项目，本报告展示 Top {len(shown)}。"
        )
        overview_title = "## 本周速览"
        table_title = f"## 本周热门 Top {len(shown)}"
    else:
        heading = f"# GitHub 每日热门项目 · {date_text}（周{weekday}）"
        scope_note = (
            "> `今日 +Star` 是 GitHub 页面显示的当日新增 Star，不是项目总 Star；"
            "排名为页面当前顺序，数字会继续变化。"
        )
        overview_title = "## 今日速览"
        table_title = "## 完整榜单"

    lines: list[str] = [
        heading,
        "",
        f"> 抓取时间：{time_text}（Asia/Shanghai）  ",
        f"> 数据来源：[GitHub Trending · {words['source']}]"
        f"({TRENDING_URLS[period]})  ",
        scope_note,
        "",
        overview_title,
        "",
        f"- **{word}新增最多**：{top_gainers_text}",
        f"- **语言分布**：{language_text}",
        f"- **热度概况**：共收录 {len(repos)} 个项目，其中 {fast_growing} 个项目{word}新增至少 500 Star。",
        "",
        table_title,
        "",
        f"| # | 项目 | 语言 | {word} +Star | 总 Star | 热度标签 | 项目简介 |",
        "|---:|---|---|---:|---:|---|---|",
    ]

    for item in shown:
        description = escape_markdown_cell(item.description) or "（仓库未填写简介，点击项目链接查看 README）"
        lines.append(
            "| {rank} | [{name}]({url}) | {language} | +{gained:,} | {total:,} | {heat} | {description} |".format(
                rank=item.rank,
                name=item.full_name,
                url=item.url,
                language=escape_markdown_cell(item.language),
                gained=item.stars_period,
                total=item.stars,
                heat=heat_label(item.stars_period, period),
                description=description,
            )
        )

    if weekly:
        lines.extend(["", "## 值得关注的 3 个项目", ""])
        for item in top_gainers:
            description = item.description or "仓库未填写简介，建议打开 README 查看"
            lines.append(
                f"- **[{item.full_name}]({item.url})**（{item.language}，"
                f"本周 +{item.stars_period:,} Star，总 Star {item.stars:,}）：{description}"
            )
        top_language, top_language_count = language_counts.most_common(1)[0]
        total_gained = sum(item.stars_period for item in shown)
        leader = top_gainers[0]
        leader_share = (
            f"，约占 Top {len(shown)} 本周新增 Star 的 "
            f"{leader.stars_period / total_gained:.0%}"
            if total_gained
            else ""
        )
        lines.extend(
            [
                "",
                "## 本周技术趋势观察",
                "",
                f"- Top {len(shown)} 中出现最多的语言是 **{top_language}**"
                f"（{top_language_count} 个项目），语言分布为：{language_text}。",
                f"- 本周新增 Star 最高的是 [{leader.full_name}]({leader.url})"
                f"（+{leader.stars_period:,}）{leader_share}。",
                f"- 完整周榜 {len(repos)} 个项目里有 {fast_growing} 个本周新增至少 500 Star；"
                "以上观察只基于本次抓取到的榜单数据，不代表榜单之外的整体趋势。",
            ]
        )

    lines.extend(
        [
            "",
            "## 怎么读这份榜单",
            "",
            ("- **今日爆发**：当天新增 Star 很高，适合优先打开项目主页看 README、Demo 和 Issue。"
             if not weekly else
             "- **本周爆发**：本周新增 Star 很高，适合优先打开项目主页看 README、Demo 和 Issue。"),
            f"- **{word}高增 / 活跃**：有明确上升势头，可以结合自己的技术栈筛选。",
            ("- **稳健热门**：当日增量不高但总 Star 高，通常是成熟工具；不要把它们误认为当天刚发布的新项目。"
             if not weekly else
             "- **稳健热门**：本周增量不高但总 Star 高，通常是成熟工具；不要把它们误认为本周刚发布的新项目。"),
            "",
            "---",
            "",
            ("由 GitHub Actions 自动抓取并生成。若当天页面获取失败，工作流会报错，不会编造数据。"
             if not weekly else
             "由 GitHub Actions 自动抓取并生成。若本周页面获取失败，工作流会报错，不会编造数据。"),
            "",
        ]
    )
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="report.md", help="Path to write the Markdown report")
    parser.add_argument("--input", help="Optional local HTML file, useful for testing without network")
    parser.add_argument(
        "--period",
        choices=["daily", "weekly"],
        help="Report period; defaults to daily, or is inferred from --url",
    )
    parser.add_argument(
        "--url",
        help="GitHub Trending URL (overrides the default URL for --period)",
    )
    parser.add_argument("--now", help="Optional ISO timestamp override for reproducible tests")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    period = args.period
    if period is None:
        period = "weekly" if args.url and "since=weekly" in args.url else "daily"
    url = args.url or TRENDING_URLS[period]
    try:
        if args.input:
            page_html = Path(args.input).read_text(encoding="utf-8")
        else:
            page_html = fetch_html(url)

        repos = parse_repositories(page_html)
        now = dt.datetime.fromisoformat(args.now) if args.now else dt.datetime.now(tz=SHANGHAI)
        if now.tzinfo is None:
            now = now.replace(tzinfo=SHANGHAI)

        report = build_report(repos, now, period)
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(report, encoding="utf-8")

        print(f"Wrote {len(repos)} repositories to {output_path}")
        for item in sorted(repos, key=lambda r: r.stars_period, reverse=True)[:3]:
            print(f"Top gainer: {item.full_name} (+{item.stars_period:,} stars, {period})")
        return 0
    except Exception as exc:  # noqa: BLE001 - workflow needs a clear non-zero failure
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
