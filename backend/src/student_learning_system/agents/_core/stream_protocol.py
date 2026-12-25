"""Shared POST event stream with backpressure, heartbeat and cancellation."""

import asyncio
import json
import logging
from contextlib import suppress

from fastapi.responses import StreamingResponse

logger = logging.getLogger(__name__)


def event_stream(run, public_errors):
    async def events():
        queue = asyncio.Queue(maxsize=64)

        async def emit(kind, value):
            await queue.put((kind, value))

        async def produce():
            try:
                result = await run(emit)
                await emit("done", result.model_dump(mode="json"))
            except public_errors as exc:
                await emit("error", str(exc))
            except Exception:
                logger.exception("Report generation failed")
                await emit("error", "生成报告失败，请重试或检查后端日志")

        task = asyncio.create_task(produce())
        try:
            while True:
                try:
                    kind, data = await asyncio.wait_for(queue.get(), 2)
                except TimeoutError:
                    if task.cancelled():
                        return
                    yield ": heartbeat\n\n"
                    continue
                yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                if kind in {"done", "error"}:
                    return
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
