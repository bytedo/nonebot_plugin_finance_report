from pydantic import BaseModel
from typing import List

class Config(BaseModel):
    # 每日发送时间 (格式 HH:MM)
    finance_report_time: str = "08:00"
    # 接收日报的群号列表
    finance_report_groups: List[str] = []
    # 接收日报的用户QQ列表
    finance_report_users: List[str] = []