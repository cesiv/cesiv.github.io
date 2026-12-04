# 觉傲博客

## 每日科技新闻

`.github/workflows/daily-tech-news.yml` 每天 UTC 01:15（北京时间 09:15）运行，也可以在
Actions 页面用 **workflow_dispatch** 手动运行。它使用 Python 标准库抓取公开 RSS/Atom
源，并通过 MyMemory 免费接口尝试将标题和 feed 摘要翻译成中文；不需要任何 Secret 或额外
Python 依赖。

默认来源覆盖技术/编程和科技财经：

- Hacker News、GitHub Blog、InfoQ（技术/编程）
- TechCrunch、CNBC Technology（科技财经）

来源配置在 `scripts/fetch_news.py` 的 `DEFAULT_FEEDS` 中，包含 URL、来源名称和分类，
可以直接修改。也可以通过 `NEWS_FEEDS`（逗号分隔 URL）临时替换，或重复使用
`--feed URL`；`NEWS_MAX_ARTICLES` 限制每次文章数。

本地运行（Python 3.9+，无需环境变量或密钥）：

```bash
python scripts/fetch_news.py
python scripts/fetch_news.py --translate-existing
python -m unittest discover -s scripts -p 'test_*.py'
```

`--translate-existing` 可单独补译已生成但尚未翻译的新闻，不会联网抓取 feed 或创建新文章。
文章将显示中文标题/摘要和原文；中文部分会明确标注为 MyMemory 机器翻译、未经人工校对。
每次运行最多请求 4500 个字符，低于 MyMemory 公布的匿名免费 5000 字符/日额度；服务
不可用或额度不足时保留原文，并记录警告，不会因此丢失文章。翻译时，RSS 标题和摘要会
发送给 MyMemory；如不希望发送，可暂时移除 `scripts/fetch_news.py` 中的翻译调用。
仍出现在 feed 中、且由本脚本生成的旧文章会原位补上翻译，不会创建重复文章。
脚本按原文链接稳定去重，重复运行不会重复生成文章；feed 超时、无效 XML、缺标题或链接
的条目会被清晰记录并跳过。仅使用来源公开提供的 RSS/Atom，不绕过登录、robots 限制或
付费墙，也不会高频抓取。
