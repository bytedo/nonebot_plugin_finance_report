import asyncio
import datetime
from pathlib import Path

import requests
import yfinance as yf
from nonebot import get_bots, get_driver, logger, on_command, require
from nonebot.plugin import PluginMetadata
from nonebot.params import CommandArg
from nonebot.utils import run_sync
from nonebot.adapters.onebot.v11 import Bot, GroupMessageEvent, Message, MessageEvent, PrivateMessageEvent
from nonebot.exception import FinishedException
from .gold import get_domestic_gold_data
from .store import SubscriptionStore, normalize_time

# --- 插件元数据 ---
__plugin_meta__ = PluginMetadata(
    name="每日财经日报",
    description="每日定时推送全球主要指数、上金所 Au99.99 和比特币的涨跌幅简报。",
    usage="指令：财经日报 / 开启财经日报 8:00 / 财经日报状态 / 取消财经日报",
    type="application",
    homepage="https://github.com/bytedo/nonebot_plugin_financial_daily",
    supported_adapters={"~onebot.v11"},
    extra={"author": "bytedo"},
)

require("nonebot_plugin_apscheduler")
from nonebot_plugin_apscheduler import scheduler

data_path = (Path.cwd() / "data" / "nonebot_plugin_financial_daily" / "subscriptions.json").resolve()
subscription_store = SubscriptionStore(data_path)


def _session_for_event(event: MessageEvent) -> tuple[str, str] | None:
    if isinstance(event, GroupMessageEvent):
        return ("group", str(event.group_id))
    if isinstance(event, PrivateMessageEvent):
        return ("private", str(event.user_id))
    return None


def _session_label(session: tuple[str, str]) -> str:
    kind, target_id = session
    return f"群 {target_id}" if kind == "group" else f"私聊 {target_id}"


def _can_manage_subscription(event: MessageEvent) -> bool:
    if isinstance(event, PrivateMessageEvent):
        return True
    if not isinstance(event, GroupMessageEvent):
        return False
    if event.sender.role in {"owner", "admin"}:
        return True
    return str(event.user_id) in get_driver().config.superusers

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
    
    # 准确的“今天是今年的第几天” (1-365/366)
    days_passed = now.timetuple().tm_yday 
    # 今年的总天数 (平年365，闰年366)
    total_days = (end - start).days
    # 计算精确到秒的百分比
    year_percent = ((now - start).total_seconds() / (end - start).total_seconds()) * 100

    # B. 映射
    sina_map = {
        "sh": "sh000001", "sz": "sz399001", "cy": "sz399006"
    }
    yahoo_map = {
        "nk": "^N225", "sp": "^GSPC", "ns": "^IXIC", "dj": "^DJI",
        "btc": "BTC-USD"
    }

    # C. 获取数据
    sina_data = get_sina_data(list(sina_map.values()))
    yahoo_df = get_yahoo_data(list(yahoo_map.values()))
    domestic_gold = get_domestic_gold_data()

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
    # 这里应用了天数修改，显示格式如：(100/365)
    lines.append(f"📊 今年过去了: {year_percent:.2f}% ({days_passed}/{total_days})")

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

    # 2. 国内黄金 & 比特币
    if domestic_gold:
        g_pct = domestic_gold.change_percent
        g_icon = "📈" if g_pct > 0 else "📉" if g_pct < 0 else ""
        g_pct_text = f"{g_icon}{g_pct:+.2f}%" if g_pct else "0%"
        lines.append(
            f"💰 国内金价(Au99.99): ¥{domestic_gold.price:.2f} {g_pct_text}"
        )
    else:
        lines.append("💰 国内金价(Au99.99): ⚠️获取失败")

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

def _command_time(args: Message) -> str | None:
    values = args.extract_plain_text().strip().split()
    if len(values) != 1:
        return None
    return normalize_time(values[0])


enable_cmd = on_command("开启财经日报", priority=4, block=True)


@enable_cmd.handle()
async def _(event: MessageEvent, args: Message = CommandArg()):
    session = _session_for_event(event)
    schedule_time = _command_time(args)
    if session is None:
        await enable_cmd.finish("该指令只能在私聊或群聊中使用。")
    if not _can_manage_subscription(event):
        await enable_cmd.finish("只有群主、管理员或 Bot 超级用户可以修改本群的财经日报设置。")
    if schedule_time is None:
        await enable_cmd.finish("用法：开启财经日报 8:00（每个会话只能设置一个时间）")

    try:
        subscription_store.set(*session, schedule_time)
    except OSError as error:
        logger.error("财经日报订阅保存失败: {}", error)
        await enable_cmd.finish("财经日报设置保存失败，请稍后再试。")
    await enable_cmd.finish(f"已开启财经日报，{_session_label(session)}每天 {schedule_time} 推送。")


cancel_cmd = on_command("取消财经日报", priority=4, block=True)


@cancel_cmd.handle()
async def _(event: MessageEvent):
    session = _session_for_event(event)
    if session is None:
        await cancel_cmd.finish("该指令只能在私聊或群聊中使用。")
    if not _can_manage_subscription(event):
        await cancel_cmd.finish("只有群主、管理员或 Bot 超级用户可以修改本群的财经日报设置。")
    try:
        removed = subscription_store.remove(*session)
    except OSError as error:
        logger.error("财经日报订阅取消失败: {}", error)
        await cancel_cmd.finish("财经日报设置保存失败，请稍后再试。")
    if removed:
        await cancel_cmd.finish(f"已取消财经日报，{_session_label(session)}不再自动推送。")
    await cancel_cmd.finish(f"{_session_label(session)}当前没有开启财经日报。")


status_cmd = on_command("财经日报状态", priority=4, block=True)


@status_cmd.handle()
async def _(event: MessageEvent):
    session = _session_for_event(event)
    if session is None:
        await status_cmd.finish("该指令只能在私聊或群聊中使用。")
    subscription = subscription_store.get(*session)
    if subscription is None:
        await status_cmd.finish(f"{_session_label(session)}当前未开启财经日报。")
    await status_cmd.finish(f"{_session_label(session)}的财经日报推送时间为每天 {subscription.time}。")


async def send_due_reports():
    now = datetime.datetime.now()
    schedule_time = now.strftime("%H:%M")
    due = subscription_store.due(schedule_time, now.date())
    if not due:
        return

    bot = next((item for item in get_bots().values() if isinstance(item, Bot)), None)
    if bot is None:
        logger.warning("财经日报到点但未检测到 Bot 连接，跳过本次发送。")
        return

    try:
        logger.info("财经日报到点，开始生成报表（{}，{} 个会话）", schedule_time, len(due))
        report_msg = await run_sync(fetch_market_data_sync)()
        if not report_msg:
            logger.warning("财经日报内容为空，跳过发送")
            return

        sent_keys: list[str] = []
        for subscription in due:
            current = subscription_store.get(
                subscription.session_type,
                subscription.target_id,
            )
            if current is None or current.time != subscription.time:
                continue
            try:
                if subscription.session_type == "private":
                    await bot.send_private_msg(
                        user_id=int(subscription.target_id),
                        message=report_msg,
                    )
                    target = f"用户 {subscription.target_id}"
                else:
                    await bot.send_group_msg(
                        group_id=int(subscription.target_id),
                        message=report_msg,
                    )
                    target = f"群 {subscription.target_id}"
                await asyncio.sleep(2)
                sent_keys.append(subscription.key)
                logger.info("财经日报发送成功: {}", target)
            except Exception as e:
                logger.error(
                    "财经日报发送失败 ({}:{}): {}",
                    subscription.session_type,
                    subscription.target_id,
                    e,
                )
        subscription_store.mark_sent(sent_keys, now.date())
    except Exception as e:
        logger.error("财经日报定时任务发生错误: {}", e)

# 设置定时器
try:
    scheduler.add_job(
        send_due_reports,
        "cron",
        minute="*",
        id="finance_daily_job",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=30,
    )
    logger.info("财经日报插件已就绪")
except Exception as e:
    logger.error(f"定时任务设置失败: {e}")
