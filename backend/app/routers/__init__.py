"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import loan, resource, cross_module

# 固定 /api/loan、/api/cross 路径需在通配 /api/{module} 之前注册。
ROUTERS = [loan, cross_module, resource]
