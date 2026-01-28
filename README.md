<div align="center">
  <a href="https://v2.nonebot.dev/store"><img src="https://github.com/A-kirami/nonebot-plugin-template/blob/resources/nbp_logo.png" width="180" height="180" alt="NoneBotPluginLogo"></a>
  <br>
  <p><img src="https://github.com/A-kirami/nonebot-plugin-template/blob/resources/NoneBotPlugin.svg" width="240" alt="NoneBotPluginText"></p>
</div>

<div align="center">

# nonebot-plugin-finance-report

_✨ 每日定时推送全球财经简报（A股/美股/黄金/BTC） ✨_

<a href="./LICENSE">
    <img src="https://img.shields.io/github/license/你的用户名/nonebot-plugin-finance-report.svg" alt="license">
</a>
<a href="https://pypi.python.org/pypi/nonebot-plugin-finance-report">
    <img src="https://img.shields.io/pypi/v/nonebot-plugin-finance-report.svg" alt="pypi">
</a>
<img src="https://img.shields.io/badge/python-3.8+-blue.svg" alt="python">

</div>

## 📖 介绍

一款基于 NoneBot2 的每日财经日报插件。
采用 **混合数据源 (Hybrid Source)** 方案：

* **A股 (上证/深证/创业板)**：使用新浪财经接口，秒级响应，数据稳定。
* **国际 (美股/黄金/Crypto)**：使用 Yahoo Finance，覆盖全面。

解决了单一数据源（如 Yahoo）抓取 A 股数据经常缺失的问题。

## 💿 安装

<details>
<summary>使用 nb-cli 安装</summary>
<pre><code>nb plugin install nonebot-plugin-finance-report</code></pre>
</details>

<details>
<summary>使用 pip 安装</summary>
<pre><code>pip install nonebot-plugin-finance-report</code></pre>
</details>

## ⚙️ 配置

在 `.env` 文件中添加以下配置：

```properties
# 每日发送时间 (格式 HH:MM)
FINANCE_REPORT_TIME="08:00"

# 接收日报的群号列表
FINANCE_REPORT_GROUPS=["123456789", "987654321"]

# 接收日报的用户QQ列表 (必须是Bot好友)
FINANCE_REPORT_USERS=["1145141919"]
```


## 🎉 使用

### 1. 手动触发

发送指令：`财经日报`

> Bot 将立即抓取最新数据并回复。

### 2. 定时推送

每天到达配置的 `FINANCE_REPORT_TIME` 时，Bot 会自动向指定群和用户发送日报。

## 📸 效果图

```
📅 今天是: 2026年01月27日
📊 今年过去了: 7.12%
📈 上证指数: 4132.60 📉-0.08%
 　  深证成指: 14316.64 📉-0.85%
 　  创业板指: 3319.15 📉-0.92%
 　  日经指数: 52885.25 0%
 　  标普500: 6950.23 📈+0.49%
 　  纳斯达克: 23601.36 📈+0.43%
 　  道琼斯: 49412.40 📈+0.64%
💰 黄金价格: ¥1144.45 📈+3.10%
🪙 比特币价格: $88307.94 📈+2.03%
```

```

---
```
