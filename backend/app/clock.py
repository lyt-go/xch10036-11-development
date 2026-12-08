"""可替换的业务时钟：默认取系统时间，测试可冻结到指定时刻。

外协审批委托有明确的授权期限，领域逻辑统一通过 ``now()`` 取当前时间，
避免在业务代码里直接调用 ``datetime.now()`` 导致期限边界无法测试。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional


class Clock:
    """进程内单例时钟；测试用 ``freeze`` 冻结、用 ``reset`` 还原。"""

    def __init__(self) -> None:
        self._frozen: Optional[datetime] = None

    def now(self) -> datetime:
        return self._frozen if self._frozen is not None else datetime.now()

    def freeze(self, value: datetime) -> None:
        self._frozen = value

    def reset(self) -> None:
        self._frozen = None


clock = Clock()


def now() -> datetime:
    """业务代码统一使用的当前时间入口。"""
    return clock.now()


def stamp() -> str:
    """时间戳字符串，落到记录字段里。"""
    return now().strftime("%Y-%m-%d %H:%M:%S")
