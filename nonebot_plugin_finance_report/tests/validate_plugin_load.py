from __future__ import annotations

import importlib
import os
import sys
import tempfile
import types
from pathlib import Path

import nonebot
from nonebot.adapters.onebot.v11 import GroupMessageEvent, Message, PrivateMessageEvent


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
if importlib.util.find_spec("yfinance") is None:
    yfinance = types.ModuleType("yfinance")
    yfinance.download = lambda *args, **kwargs: None
    sys.modules["yfinance"] = yfinance

with tempfile.TemporaryDirectory() as directory:
    previous = Path.cwd()
    os.chdir(directory)
    try:
        nonebot.init()
        module = importlib.import_module(ROOT.name)
        assert module.enable_cmd.priority == 4
        assert module.cancel_cmd.priority == 4
        assert module.status_cmd.priority == 4
        assert module._command_time(Message("8:00")) == "08:00"
        assert module._command_time(Message("8:00 9:00")) is None
        assert module.subscription_store.all() == ()
        assert module.data_path.parent == Path(directory) / "data" / "nonebot_plugin_financial_daily"
        group_message = Message("开启财经日报 8:00")
        group_event = GroupMessageEvent(
            time=1,
            self_id=10000,
            post_type="message",
            sub_type="normal",
            user_id=10001,
            message_type="group",
            message_id=1,
            message=group_message,
            original_message=group_message,
            raw_message=str(group_message),
            font=0,
            sender={"role": "admin"},
            group_id=10002,
        )
        private_message = Message("开启财经日报 9:00")
        private_event = PrivateMessageEvent(
            time=1,
            self_id=10000,
            post_type="message",
            sub_type="friend",
            user_id=10003,
            message_type="private",
            message_id=2,
            message=private_message,
            original_message=private_message,
            raw_message=str(private_message),
            font=0,
            sender={},
        )
        assert module._session_for_event(group_event) == ("group", "10002")
        assert module._session_for_event(private_event) == ("private", "10003")
        assert module._can_manage_subscription(group_event)
        assert module._can_manage_subscription(private_event)
        job = module.scheduler.get_job("finance_daily_job")
        assert job is not None

        requested_tickers = []
        module.get_sina_data = lambda _: {}

        def fake_yahoo_data(tickers):
            requested_tickers.extend(tickers)
            return None

        module.get_yahoo_data = fake_yahoo_data
        module.get_domestic_gold_data = lambda: types.SimpleNamespace(
            price=931.50,
            change_percent=2.94,
            as_of="08-06 10:30",
        )
        report = module.fetch_market_data_sync()
        assert set(requested_tickers) == {
            "^N225",
            "^GSPC",
            "^IXIC",
            "^DJI",
            "BTC-USD",
        }
        assert "GC=F" not in requested_tickers
        assert "CNY=X" not in requested_tickers
        assert "国内金价(Au99.99): ¥931.50 📈+2.94%" in report
        assert "/克" not in report
        assert "（08-06 10:30）" not in report
        assert "黄金价格:" not in report
    finally:
        os.chdir(previous)

print("plugin_import_ok")
