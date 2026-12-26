"""
Log routes module
"""

import asyncio
import json
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import (
    APIRouter,
    Body,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.auth import is_admin
from app.log.logger import get_log_routes_logger
from app.service.error_log import error_log_service

router = APIRouter(prefix="/api/logs", tags=["logs"])

logger = get_log_routes_logger()


class ErrorLogListItem(BaseModel):
    id: int
    gemini_key: Optional[str] = None
    error_type: Optional[str] = None
    error_code: Optional[int] = None
    model_name: Optional[str] = None
    request_time: Optional[datetime] = None


class ErrorLogListResponse(BaseModel):
    logs: List[ErrorLogListItem]
    total: int


@router.get("/errors", response_model=ErrorLogListResponse)
async def get_error_logs_api(
    request: Request,
    limit: int = Query(10, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    key_search: Optional[str] = Query(
        None, description="Search term for Gemini key (partial match)"
    ),
    error_search: Optional[str] = Query(
        None, description="Search term for error type or log message"
    ),
    error_code_search: Optional[str] = Query(
        None, description="Search term for error code"
    ),
    start_date: Optional[datetime] = Query(
        None, description="Start datetime for filtering"
    ),
    end_date: Optional[datetime] = Query(
        None, description="End datetime for filtering"
    ),
    sort_by: str = Query(
        "id", description="Field to sort by (e.g., 'id', 'request_time')"
    ),
    sort_order: str = Query("desc", description="Sort order ('asc' or 'desc')"),
):
    """
    Get the error log list (returns error codes), with filtering and sorting

    Args:
        request: request object
        limit: maximum count
        offset: offset
        key_search: key search
        error_search: error search (may search type or log content, decided by the DB layer)
        error_code_search: error code search
        start_date: start date
        end_date: end date
        sort_by: sort field
        sort_order: sort order

    Returns:
        ErrorLogListResponse: An object containing the list of logs (with error_code) and the total count.
    """
    if not is_admin(request):
        logger.warning("Unauthorized access attempt to error logs list")
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        result = await error_log_service.process_get_error_logs(
            limit=limit,
            offset=offset,
            key_search=key_search,
            error_search=error_search,
            error_code_search=error_code_search,
            start_date=start_date,
            end_date=end_date,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        logs_data = result["logs"]
        total_count = result["total"]

        validated_logs = [ErrorLogListItem(**log) for log in logs_data]
        return ErrorLogListResponse(logs=validated_logs, total=total_count)
    except Exception as e:
        logger.exception(f"Failed to get error logs list: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get error logs list: {str(e)}"
        )


class ErrorLogDetailResponse(BaseModel):
    id: int
    gemini_key: Optional[str] = None
    error_type: Optional[str] = None
    error_log: Optional[str] = None
    request_msg: Optional[str] = None
    model_name: Optional[str] = None
    request_time: Optional[datetime] = None
    error_code: Optional[int] = None


class SuccessLogDetailResponse(BaseModel):
    id: int
    request_log_id: Optional[int] = None
    api_key: Optional[str] = None
    model_name: Optional[str] = None
    status_code: Optional[int] = 200
    latency_ms: Optional[int] = None
    request_body: Optional[str] = None
    response_body: Optional[str] = None
    request_time: Optional[str] = None


@router.get("/errors/{log_id}/details", response_model=ErrorLogDetailResponse)
async def get_error_log_detail_api(request: Request, log_id: int = Path(..., ge=1)):
    """
    Get detailed information of an error log by log ID (including error_log and request_msg)
    """
    if not is_admin(request):
        logger.warning(
            f"Unauthorized access attempt to error log details for ID: {log_id}"
        )
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        log_details = await error_log_service.process_get_error_log_details(
            log_id=log_id
        )
        if not log_details:
            raise HTTPException(status_code=404, detail="Error log not found")

        return ErrorLogDetailResponse(**log_details)
    except HTTPException as http_exc:
        raise http_exc
    except Exception as e:
        logger.exception(f"Failed to get error log details for ID {log_id}: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get error log details: {str(e)}"
        )


@router.get("/errors/lookup", response_model=ErrorLogDetailResponse)
async def lookup_error_log_by_info(
    request: Request,
    gemini_key: str = Query(..., description="Full Gemini key"),
    timestamp: datetime = Query(..., description="Request time (ISO8601)"),
    status_code: Optional[int] = Query(None, description="Error code (optional)"),
    window_seconds: int = Query(
        100, ge=1, le=300, description="Time window (seconds), default 100 seconds"
    ),
):
    """
    Find the details of the best matching error log by key / error code / time window.
    """
    if not is_admin(request):
        logger.warning("Unauthorized access attempt to lookup error log by info")
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        detail = await error_log_service.process_find_error_log_by_info(
            gemini_key=gemini_key,
            timestamp=timestamp,
            status_code=status_code,
            window_seconds=window_seconds,
        )
        if not detail:
            raise HTTPException(status_code=404, detail="No matching error log found")
        return ErrorLogDetailResponse(**detail)
    except HTTPException as http_exc:
        raise http_exc
    except Exception as e:
        logger.exception(
            f"Failed to lookup error log by info for key=***{gemini_key[-4:] if gemini_key else ''}: {str(e)}"
        )
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/success/lookup", response_model=SuccessLogDetailResponse)
async def lookup_success_log_by_info(
    request: Request,
    gemini_key: str = Query(..., description="Full API key"),
    timestamp: datetime = Query(..., description="Request time (ISO8601)"),
    status_code: Optional[int] = Query(None, description="Status code (optional)"),
    window_seconds: int = Query(
        100, ge=1, le=300, description="Time window (seconds), default 100 seconds"
    ),
):
    """
    Find the details of the best matching successful request by key / status code / time window.
    """
    if not is_admin(request):
        logger.warning("Unauthorized access attempt to lookup success log by info")
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        from app.database import services as db_services

        detail = await db_services.find_success_log_by_info(
            gemini_key=gemini_key,
            timestamp=timestamp,
            status_code=status_code,
            window_seconds=window_seconds,
        )
        if not detail:
            raise HTTPException(status_code=404, detail="No matching success log found")
        return SuccessLogDetailResponse(**detail)
    except HTTPException as http_exc:
        raise http_exc
    except Exception as e:
        logger.exception(
            f"Failed to lookup success log by info for key=***{gemini_key[-4:] if gemini_key else ''}: {str(e)}"
        )
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/success/lookup-stream")
async def lookup_success_log_stream_api(
    request: Request,
    gemini_key: str = Query(..., description="Full API key"),
    timestamp: datetime = Query(..., description="Request time (ISO8601)"),
    status_code: Optional[int] = Query(None, description="Status code (optional)"),
    window_seconds: int = Query(
        100, ge=1, le=300, description="Time window (seconds), default 100 seconds"
    ),
):
    """
    Progressively stream successful request details over a single connection:
    Phase 1: immediately send the meta metadata event (dialog appears within seconds)
    Phase 2: stream response_body in chunks (received and shown first)
    Phase 3: stream request_body in chunks
    Phase 4: complete
    Detect client disconnection immediately and abort the data transfer.
    """
    if not is_admin(request):
        logger.warning("Unauthorized access attempt to stream lookup success log")
        raise HTTPException(status_code=401, detail="Not authenticated")

    from app.database import services as db_services

    detail = await db_services.find_success_log_by_info(
        gemini_key=gemini_key,
        timestamp=timestamp,
        status_code=status_code,
        window_seconds=window_seconds,
    )
    if not detail:
        raise HTTPException(status_code=404, detail="No matching success log found")

    async def event_generator():
        chunk_size = 16384  # 16KB per chunk

        # 1. Send the meta event
        meta_payload = {
            "id": detail.get("id"),
            "api_key": detail.get("api_key"),
            "model_name": detail.get("model_name"),
            "status_code": detail.get("status_code", 200),
            "latency_ms": detail.get("latency_ms"),
            "request_time": detail.get("request_time"),
        }
        yield f"event: meta\ndata: {json.dumps(meta_payload, ensure_ascii=False)}\n\n"

        if await request.is_disconnected():
            return

        # 2. Send response_body in chunks first
        response_body = detail.get("response_body") or ""
        if response_body:
            for i in range(0, len(response_body), chunk_size):
                if await request.is_disconnected():
                    return
                chunk = response_body[i : i + chunk_size]
                yield f"event: response_chunk\ndata: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
        yield "event: response_end\ndata: {}\n\n"

        if await request.is_disconnected():
            return

        # 3. Then send request_body in chunks
        request_body = detail.get("request_body") or ""
        if request_body:
            for i in range(0, len(request_body), chunk_size):
                if await request.is_disconnected():
                    return
                chunk = request_body[i : i + chunk_size]
                yield f"event: request_chunk\ndata: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
        yield "event: request_end\ndata: {}\n\n"

        # 4. Transfer complete
        yield "event: complete\ndata: {}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/errors", status_code=status.HTTP_204_NO_CONTENT)
async def delete_error_logs_bulk_api(
    request: Request, payload: Dict[str, List[int]] = Body(...)
):
    """
    Bulk delete error logs (async)
    """
    if not is_admin(request):
        logger.warning("Unauthorized access attempt to bulk delete error logs")
        raise HTTPException(status_code=401, detail="Not authenticated")

    log_ids = payload.get("ids")
    if not log_ids:
        raise HTTPException(status_code=400, detail="No log IDs provided for deletion.")

    try:
        deleted_count = await error_log_service.process_delete_error_logs_by_ids(
            log_ids
        )
        # Note: the async function returns the number of attempted deletions, which may not be exact
        logger.info(
            f"Attempted bulk deletion for {deleted_count} error logs with IDs: {log_ids}"
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except Exception as e:
        logger.exception(f"Error bulk deleting error logs with IDs {log_ids}: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Internal server error during bulk deletion"
        )


@router.delete("/errors/all", status_code=status.HTTP_204_NO_CONTENT)
async def delete_all_error_logs_api(request: Request):
    """
    Delete all error logs (async)
    """
    if not is_admin(request):
        logger.warning("Unauthorized access attempt to delete all error logs")
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        await error_log_service.process_delete_all_error_logs()
        logger.info("Successfully deleted all error logs.")
        # No body needed for 204 response
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except Exception as e:
        logger.exception(f"Error deleting all error logs: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Internal server error during deletion of all logs"
        )


@router.delete("/errors/{log_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_error_log_api(request: Request, log_id: int = Path(..., ge=1)):
    """
    Delete a single error log (async)
    """
    if not is_admin(request):
        logger.warning(f"Unauthorized access attempt to delete error log ID: {log_id}")
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        success = await error_log_service.process_delete_error_log_by_id(log_id)
        if not success:
            # The service layer now returns False when not found; we convert that to a 404 here
            raise HTTPException(
                status_code=404, detail=f"Error log with ID {log_id} not found"
            )
        logger.info(f"Successfully deleted error log with ID: {log_id}")
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except HTTPException as http_exc:
        raise http_exc
    except Exception as e:
        logger.exception(f"Error deleting error log with ID {log_id}: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Internal server error during deletion"
        )
