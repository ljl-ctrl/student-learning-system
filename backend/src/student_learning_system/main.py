"""Synthetic local integration sandbox. Run only on 127.0.0.1."""

import sys
from contextlib import asynccontextmanager
from types import ModuleType

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from student_learning_system.core.exceptions import BusinessError
from student_learning_system.integrations.llm_gateway import LLMGatewayError
from student_learning_system.routers import register_routers
from student_learning_system.routers.deps import *  # noqa: F403
from student_learning_system.routers.deps import Error, dispose_engines, report_pdf_service
from student_learning_system.routers.workbench import error_response


@asynccontextmanager
async def lifespan(application):
    yield
    dispose_engines()


app = FastAPI(
    lifespan=lifespan,
    title="学情系统 F1–F5 · 仅供本地虚构样本联调",
    version="0.8.0",
    description="选择 X-Demo-Role 体验五类内部权限。校长仅可访问本校区学员。没有真实登录，不得用于生产。",
    responses={
        **{status_code: {"model": Error} for status_code in (403, 404, 409)},
        422: {"model": Error, "description": "Unprocessable Entity"},
    },
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.exception_handler(BusinessError)
async def business_error(request, exc):
    return error_response(exc.status, exc.code, exc.message)


@app.exception_handler(report_pdf_service.AssetError)
async def report_asset_error(request, exc):
    return error_response(502, "REPORT_ASSET_ERROR", str(exc))


@app.exception_handler(LLMGatewayError)
async def llm_error(request, exc):
    status = 504 if "Timeout" in exc.error_type else 502
    return await business_error(request, BusinessError(status, "LLM_GATEWAY_ERROR", exc.message))


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    details = [
        {
            "loc": ".".join(str(part) for part in err.get("loc", ())),
            "msg": str(err.get("msg", "")),
            "type": str(err.get("type", "")),
        }
        for err in exc.errors()[:12]
    ]
    fields = "、".join(dict.fromkeys(item["loc"] for item in details if item["loc"]))
    message = f"请求参数校验失败：{fields}" if fields else "请检查请求字段、检测题数、身份和幂等键"
    return error_response(422, "INVALID_INPUT", message, details=details)


register_routers(app)


_COMPAT_MODULES = tuple(
    module
    for module_name, module in tuple(sys.modules.items())
    if module_name.startswith(__package__ + ".routers.") and module_name != __package__ + ".routers"
)


def __getattr__(name):
    for module in _COMPAT_MODULES:
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _RouterCompatModule(ModuleType):
    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        if name.startswith("__"):
            return
        for module in _COMPAT_MODULES:
            if hasattr(module, name):
                setattr(module, name, value)


sys.modules[__name__].__class__ = _RouterCompatModule
