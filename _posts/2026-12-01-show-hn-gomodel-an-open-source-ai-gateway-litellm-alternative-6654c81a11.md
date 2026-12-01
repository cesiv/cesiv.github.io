---
layout: post
title: "Show HN: GoModel – an open-source AI gateway – LiteLLM alternative"
published: true
categories:
  - "技术/编程"
tags:
  - 科技
date: 2026-12-01
source_url: "https://gomodel.enterpilot.io/"
source: "Hacker News"
author: "santiago-pl"
published_at: "Tue, 01 Dec 2026 14:24:52 +0000"
---

> 自动抓取/原文摘要；未使用 AI 翻译或改写。

**来源**：Hacker News  
**分类**：技术/编程  
**发布时间**：Tue, 01 Dec 2026 14:24:52 +0000  

### 原文标题

Show HN: GoModel – an open-source AI gateway – LiteLLM alternative

### 原文摘要

In April 2026 I launched GoModel on HN. GoModel was 4-month-old project those days and nobody used it in prod. I'm grateful for the warm and enthusiastic reactions. Today GoModel has 145K+ docker pulls, 45+ contributors. Some companies decided to migrate from LiteLLM or OmniRoute. Wait - what is AI gateway ? It's software for governing AI - you route all your traffic through it, and you can measure every dollar spend, observe every request, set-up budgets, rate limits, or block anything with guardrails. Also, with an AI gateway you can talk to all providers / models with one dialect - OpenAI-compatible API or Anthropic-compatible API. What did we ship since April ? MCP proxy, guardrails, plugin system, messages/Anthropic-compatible api, rate limits, LiteLLM migration command, 25+ new providers, early enterprise version, and more. This year: - LiteLLM was compromised two times - PortkeyAI stopped maintaining the open-source project after being acquired by Palo Alto Networks - TensorZero stopped operating and return the money to investors I believe that there is still a huge need for a fast, reliable, AI gateway on the market. Also, I believe that GoModel is the fastest AI gateway on the market with a reasonable set of features as of today. I run an open-source self-reproducible benchmark. Some people ask about it during my first Show HN post (link below). In comparison to LiteLLM: - 17x smaller docker image (23 MB vs 396 MB) - 26x lower p50 latency (gateway overhead) - consumes 23x less memory There is still long way ahead, today I'd like to ask - what's stopping you from giving a chance to it in prod? I'd appreciate any feedback Links: GitHub: https://github.com/ENTERPILOT/GoModel/ April thread: https://news.ycombinator.com/item?id=47849097 Benchmark: https://github.com/ENTERPILOT/ai-gateway-reproducible-benchm... Comments URL: https://news.ycombinator.com/item?id=50715415 Points: 17 # Comments: 4

[阅读原文](https://gomodel.enterpilot.io/)
