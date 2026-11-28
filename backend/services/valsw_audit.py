"""校验汇总吞异常审计汇总。"""
from __future__ import annotations

from services import valsw as core
from backend.services import valsw_cutover as cut
from backend.services import valsw_dualwrite as dual


def audit_summary():
    return {
        "core": core.dashboard(),
        "cutover": cut.board(),
        "dual": dual.dual_board(),
        "half": core.half_fix_display(),
    }
