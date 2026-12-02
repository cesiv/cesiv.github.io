# 觉傲博客

## 每日中文国际新闻

`.github/workflows/daily-tech-news.yml` 每天 UTC 01:15（北京时间 09:15）运行，也可以在
Actions 页面用 **workflow_dispatch** 手动运行。它使用 Python 标准库抓取公开 RSS/Atom
源，生成中文 Jekyll 新闻文章，不调用翻译/AI 服务，也不需要任何 Secret。当前收录
BBC 中文、德国之声中文网和法国国际广播电台的中文新闻；文章保留媒体来源、原文链接
和发布时间。它聚合的是这些媒体发布的中文报道，不会把外文文章伪装成已翻译内容。

来源配置在 `scripts/fetch_news.py` 的 `DEFAULT_FEEDS` 中，包含 URL、来源名称和分类，
可以直接修改。也可以通过 `NEWS_FEEDS`（逗号分隔 URL）临时替换，或重复使用
`--feed URL`；`NEWS_MAX_ARTICLES` 限制每次文章数。

本地运行（Python 3.9+，无需环境变量或密钥）：

```bash
python scripts/fetch_news.py
python -m unittest discover -s scripts -p 'test_*.py'
```

脚本按原文链接稳定去重，并轮流选取各来源的新闻，避免单一来源占满每日列表；重复
运行不会重复生成文章。Feed 超时、无效 XML、缺标题或链接的条目会被清晰记录并跳过。
仅使用来源公开提供的 RSS/Atom，不绕过登录、robots 限制或付费墙，也不会高频抓取。
