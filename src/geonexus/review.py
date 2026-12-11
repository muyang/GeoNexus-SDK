"""审批状态词表 —— 卡片与方案**共用同一套**取值。

定义已移入内核包 :mod:`geonexus_core.registry.vocab`：注册中心的条目模型本身
就带审核状态，词表跟着数据模型走才不会分叉。这里只做 re-export，保证
``geonexus.review`` 这个旧路径继续可用。
"""

from __future__ import annotations

from geonexus_core.registry.vocab import (
    ALLOWED_TRANSITIONS,
    REVIEW_STATUSES,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
)

__all__ = [
    "STATUS_PENDING",
    "STATUS_APPROVED",
    "STATUS_REJECTED",
    "REVIEW_STATUSES",
    "ALLOWED_TRANSITIONS",
]
