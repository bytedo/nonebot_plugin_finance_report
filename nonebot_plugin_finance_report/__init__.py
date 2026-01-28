import datetime
import asyncio
import requests
import yfinance as yf
from nonebot import require, logger, get_bot, on_command, get_plugin_config
from nonebot.plugin import PluginMetadata
from nonebot.utils import run_sync
from nonebot.adapters.onebot.v11 import Bot
from nonebot.exception import FinishedException
from .config import Config

# --- 插件元数据 ---
__plugin_meta__ = PluginMetadata(
    name="每日财经日报",
    description="每日定时推送全球主要指数（A股/美股/黄金/比特币）的涨跌幅简报，支持混合数据源。",
    usage="指令：财经日报",
    type="application",
    homepage="https://github.com/bytedo/nonebot-plugin-finance-report",
    config=Config,
    supported_adapters={"~onebot.v11"},
)

require("nonebot_plugin_apscheduler")
from nonebot_plugin_apscheduler import scheduler

plugin_config = get_plugin_config(Config)

def get_sina_data(code_list):
    """从新浪获取A股数据"""
    if not code_list: return {}
    url = f"http://hq.sinajs.cn/list={','.join(code_list)}"
    headers = {"Referer": "http://finance.sina.com.cn"}
    results = {}
    try:
        resp = requests.get(url, headers=headers, timeout=5)
        for line in resp.text.splitlines():
            if not line or '=' not in line: continue
            
            key = line[11:line.find('=')]
            val_str = line[line.find('=')+2 : -2]
            if not val_str: continue
            
            parts = val_str.split(',')
            if len(parts) < 4: continue
            
            curr = float(parts[3])
            prev = float(parts[2])
            
            if curr == 0: curr = prev
            
            pct = 0.0
            if prev > 0:
                pct = ((curr - prev) / prev) * 100
            
            results[key] = (curr, pct)
        return results
    except Exception as e:
        logger.error(f"新浪接口报错: {e}")
        return {}

# ================= 2. Yahoo财经 (国际 - 丰富源) =================
def get_yahoo_data(tickers):
    """从Yahoo获取国际数据"""
    if not tickers: return None
    try:
        data = yf.download(tickers, period="5d", progress=False)
        return data['Close'] if 'Close' in data else data
    except Exception as e:
        logger.error(f"Yahoo接口报错: {e}")
        return None

# ================= 3. 核心拼接逻辑 =================
def fetch_market_data_sync():
    logger.info("开始获取财经日报数据...")
    
    # A. 时间进度
    now = datetime.datetime.now()
    start = datetime.datetime(now.year, 1, 1)
    end = datetime.datetime(now.year + 1, 1, 1)
    year_percent = ((now - start).total_seconds() / (end - start).total_seconds()) * 100

    # B. 映射
    sina_map = {
        "sh": "sh000001", "sz": "sz399001", "cy": "sz399006"
    }
    yahoo_map = {
        "nk": "^N225", "sp": "^GSPC", "ns": "^IXIC", "dj": "^DJI",
        "gold": "GC=F", "btc": "BTC-USD", "cny": "CNY=X"
    }

    # C. 获取数据
    sina_data = get_sina_data(list(sina_map.values()))
    yahoo_df = get_yahoo_data(list(yahoo_map.values()))

    # D. 格式化工具
    def get_fmt_str(name, val, pct, is_first_line=False):
        if pct > 0:
            icon = "📈"
        elif pct < 0:
            icon = "📉"
        else:
            icon = "" 
        
        # 强制显示正负号
        pct_str = f"{icon}{pct:+.2f}%" if pct != 0 else "0%"
        
        # 对齐前缀
        prefix = "📈 " if is_first_line else " \u3000  " 
        
        return f"{prefix}{name}: {val:.2f} {pct_str}"

    # E. 逐行拼接
    lines = []
    lines.append(f"📅 今天是: {now.strftime('%Y年%m月%d日')}")
    lines.append(f"📊 今年过去了: {year_percent:.2f}%")

    # 1. 股票指数板块
    # 上证
    if sina_map['sh'] in sina_data:
        curr, pct = sina_data[sina_map['sh']]
        lines.append(get_fmt_str("上证指数", curr, pct, is_first_line=True))
    else:
        lines.append("📈 上证指数: ⚠️无数据")

    # Yahoo 数据提取闭包
    def get_y_val(key):
        code = yahoo_map[key]
        if yahoo_df is None or code not in yahoo_df.columns: return None
        s = yahoo_df[code].dropna()
        if len(s) < 2: return None
        curr = s.iloc[-1]
        pct = ((curr - s.iloc[-2]) / s.iloc[-2]) * 100
        return (curr, pct)

    # 其他指数
    indices = [
        ("深证成指", sina_data.get(sina_map['sz'])),
        ("创业板指", sina_data.get(sina_map['cy'])),
        ("日经指数", get_y_val("nk")),
        ("标普500", get_y_val("sp")),
        ("纳斯达克", get_y_val("ns")),
        ("道琼斯", get_y_val("dj"))
    ]

    for name, data in indices:
        if data:
            lines.append(get_fmt_str(name, data[0], data[1], is_first_line=False))
        else:
            lines.append(f" \u3000  {name}: ⚠️")

    # 2. 黄金 & 比特币
    # 黄金
    g_data = get_y_val("gold")
    c_data = get_y_val("cny")
    
    if g_data and c_data:
        gold_cny = (g_data[0] * c_data[0]) / 31.1035
        g_pct = g_data[1]
        g_icon = "📈" if g_pct >= 0 else "📉"
        lines.append(f"💰 黄金价格: ¥{gold_cny:.2f} {g_icon}{g_pct:+.2f}%")
    else:
        lines.append(f"💰 黄金价格: ⚠️获取失败")

    # 比特币
    b_data = get_y_val("btc")
    if b_data:
        b_icon = "📈" if b_data[1] >= 0 else "📉"
        lines.append(f"🪙 比特币价格: ${b_data[0]:.2f} {b_icon}{b_data[1]:+.2f}%")
    else:
        lines.append("🪙 比特币价格: ⚠️")

    logger.info("财经日报数据生成完毕")
    return "\n".join(lines)


manual_cmd = on_command("财经日报", priority=5, block=True)

@manual_cmd.handle()
async def _(bot: Bot, event):
    logger.info("接收到[财经日报]指令...")
    try:
        report_msg = await run_sync(fetch_market_data_sync)()
        await manual_cmd.finish(report_msg)
    except FinishedException:
        raise
    except Exception as e:
        logger.error(f"财经日报生成失败: {e}")
        await manual_cmd.finish(f"❌ 生成失败: {e}")

async def send_daily_report():
    try:
        bot: Bot = get_bot()
    except Exception:
        logger.warning("定时任务触发时未检测到Bot连接，跳过本次发送。")
        return

    try:
        logger.info("定时任务触发，开始生成报表...")
        report_msg = await run_sync(fetch_market_data_sync)()
        if not report_msg: 
            logger.warning("报表内容为空，跳过发送")
            return
        
        # 循环发送保护
        for uid in plugin_config.finance_report_users:
            try:
                await bot.send_private_msg(user_id=int(uid), message=report_msg)
                await asyncio.sleep(2)
                logger.info(f"成功发送给用户: {uid}")
            except Exception as e:
                logger.error(f"发送给用户 {uid} 失败: {e}")

        for gid in plugin_config.finance_report_groups:
            try:
                await bot.send_group_msg(group_id=int(gid), message=report_msg)
                await asyncio.sleep(2)
                logger.info(f"成功发送给群: {gid}")
            except Exception as e:
                logger.error(f"发送给群 {gid} 失败: {e}")
                
    except Exception as e:
        logger.error(f"定时任务逻辑发生错误: {e}")

# 设置定时器
try:
    h, m = plugin_config.finance_report_time.split(":")
    if scheduler.get_job("finance_daily_job"):
        scheduler.remove_job("finance_daily_job")
    scheduler.add_job(send_daily_report, "cron", hour=h, minute=m, id="finance_daily_job")
    logger.info("✅ 财经日报插件已就绪")
except Exception as e:
    logger.error(f"定时任务设置失败: {e}")