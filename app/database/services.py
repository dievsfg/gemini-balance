"""
Database service module
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Union

from sqlalchemy import asc, delete, desc, func, insert, or_, select, update

from app.config.config import settings
from app.database.connection import database
from app.middleware.key_mask import configured_keys
from app.database.models import (
    ErrorLog,
    FileRecord,
    FileState,
    RequestLog,
    Settings,
    SuccessLog,
)
from app.log.logger import get_database_logger
from app.utils.helpers import (
    ensure_aware_local_datetime,
    format_local_iso,
    redact_key_for_logging,
    to_naive_local_datetime,
)

logger = get_database_logger()


async def get_all_settings() -> List[Dict[str, Any]]:
    """
    Get all settings

    Returns:
        List[Dict[str, Any]]: list of settings
    """
    try:
        query = select(Settings)
        result = await database.fetch_all(query)
        return [dict(row) for row in result]
    except Exception as e:
        logger.error(f"Failed to get all settings: {str(e)}")
        raise


async def get_setting(key: str) -> Optional[Dict[str, Any]]:
    """
    Get the setting for a given key

    Args:
        key: setting key name

    Returns:
        Optional[Dict[str, Any]]: setting info, or None if it does not exist
    """
    try:
        query = select(Settings).where(Settings.key == key)
        result = await database.fetch_one(query)
        return dict(result) if result else None
    except Exception as e:
        logger.error(f"Failed to get setting {key}: {str(e)}")
        raise


async def update_setting(
    key: str, value: str, description: Optional[str] = None
) -> bool:
    """
    Update a setting

    Args:
        key: setting key name
        value: setting value
        description: setting description

    Returns:
        bool: whether the update succeeded
    """
    try:
        # Check whether the setting exists
        setting = await get_setting(key)

        if setting:
            # Update the setting
            query = (
                update(Settings)
                .where(Settings.key == key)
                .values(
                    value=value,
                    description=description if description else setting["description"],
                    updated_at=datetime.now(),
                )
            )
            await database.execute(query)
            logger.info(f"Updated setting: {key}")
            return True
        else:
            # Insert the setting
            query = insert(Settings).values(
                key=key,
                value=value,
                description=description,
                created_at=datetime.now(),
                updated_at=datetime.now(),
            )
            await database.execute(query)
            logger.info(f"Inserted setting: {key}")
            return True
    except Exception as e:
        logger.error(f"Failed to update setting {key}: {str(e)}")
        return False


async def add_error_log(
    gemini_key: Optional[str] = None,
    model_name: Optional[str] = None,
    error_type: Optional[str] = None,
    error_log: Optional[str] = None,
    error_code: Optional[int] = None,
    request_msg: Optional[Union[Dict[str, Any], str]] = None,
    request_datetime: Optional[datetime] = None,
) -> bool:
    """
    Add an error log

    Args:
        gemini_key: Gemini API key
        error_log: error log
        error_code: error code (e.g. HTTP status code)
        request_msg: request message

    Returns:
        bool: whether it was added successfully
    """
    try:
        if request_msg is None:
            request_msg_json = None
        else:
            # If request_msg is a dict, convert it to a JSON string
            if isinstance(request_msg, dict):
                request_msg_json = request_msg
            elif isinstance(request_msg, str):
                try:
                    request_msg_json = json.loads(request_msg)
                except json.JSONDecodeError:
                    request_msg_json = {"message": request_msg}
            else:
                request_msg_json = None

        # Insert the error log
        query = insert(ErrorLog).values(
            gemini_key=gemini_key,
            error_type=error_type,
            error_log=error_log,
            model_name=model_name,
            error_code=error_code,
            request_msg=request_msg_json,
            request_time=(request_datetime if request_datetime else datetime.now()),
        )
        await database.execute(query)
        logger.info(f"Added error log for key: {redact_key_for_logging(gemini_key)}")
        return True
    except Exception as e:
        logger.error(f"Failed to add error log: {str(e)}")
        return False


async def get_error_logs(
    limit: int = 20,
    offset: int = 0,
    key_search: Optional[str] = None,
    error_search: Optional[str] = None,
    error_code_search: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    sort_by: str = "id",
    sort_order: str = "desc",
) -> List[Dict[str, Any]]:
    """
    Get error logs, with search, date filtering and sorting

    Args:
        limit (int): maximum count
        offset (int): offset
        key_search (Optional[str]): Gemini key search term (fuzzy match)
        error_search (Optional[str]): error type or log content search term (fuzzy match)
        error_code_search (Optional[str]): error code search term (exact match)
        start_date (Optional[datetime]): start date and time
        end_date (Optional[datetime]): end date and time
        sort_by (str): sort field (e.g. 'id', 'request_time')
        sort_order (str): sort order ('asc' or 'desc')

    Returns:
        List[Dict[str, Any]]: list of error logs
    """
    try:
        query = select(
            ErrorLog.id,
            ErrorLog.gemini_key,
            ErrorLog.model_name,
            ErrorLog.error_type,
            ErrorLog.error_log,
            ErrorLog.error_code,
            ErrorLog.request_time,
        )

        if key_search:
            matches = [k for k in {*configured_keys(), key_search} if key_search.lower() in k.lower()]
            query = query.where(or_(*[ErrorLog.gemini_key == k for k in matches]))
        if error_search:
            query = query.where(
                (ErrorLog.error_type.ilike(f"%{error_search}%"))
                | (ErrorLog.error_log.ilike(f"%{error_search}%"))
            )
        if start_date:
            query = query.where(ErrorLog.request_time >= to_naive_local_datetime(start_date))
        if end_date:
            query = query.where(ErrorLog.request_time < to_naive_local_datetime(end_date))
        if error_code_search:
            try:
                error_code_int = int(error_code_search)
                query = query.where(ErrorLog.error_code == error_code_int)
            except ValueError:
                logger.warning(
                    f"Invalid format for error_code_search: '{error_code_search}'. Expected an integer. Skipping error code filter."
                )

        sort_column = getattr(ErrorLog, sort_by, ErrorLog.id)
        if sort_order.lower() == "asc":
            query = query.order_by(asc(sort_column))
        else:
            query = query.order_by(desc(sort_column))

        query = query.limit(limit).offset(offset)

        result = await database.fetch_all(query)
        rows = []
        for row in result:
            item = dict(row)
            if isinstance(item.get("request_time"), datetime):
                item["request_time"] = ensure_aware_local_datetime(item["request_time"])
            rows.append(item)
        return rows
    except Exception as e:
        logger.exception(f"Failed to get error logs with filters: {str(e)}")
        raise


async def get_error_logs_count(
    key_search: Optional[str] = None,
    error_search: Optional[str] = None,
    error_code_search: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> int:
    """
    Get the total number of error logs matching the criteria

    Args:
        key_search (Optional[str]): Gemini key search term (fuzzy match)
        error_search (Optional[str]): error type or log content search term (fuzzy match)
        error_code_search (Optional[str]): error code search term (exact match)
        start_date (Optional[datetime]): start date and time
        end_date (Optional[datetime]): end date and time

    Returns:
        int: total number of logs
    """
    try:
        query = select(func.count()).select_from(ErrorLog)

        if key_search:
            matches = [k for k in {*configured_keys(), key_search} if key_search.lower() in k.lower()]
            query = query.where(or_(*[ErrorLog.gemini_key == k for k in matches]))
        if error_search:
            query = query.where(
                (ErrorLog.error_type.ilike(f"%{error_search}%"))
                | (ErrorLog.error_log.ilike(f"%{error_search}%"))
            )
        if start_date:
            query = query.where(ErrorLog.request_time >= to_naive_local_datetime(start_date))
        if end_date:
            query = query.where(ErrorLog.request_time < to_naive_local_datetime(end_date))
        if error_code_search:
            try:
                error_code_int = int(error_code_search)
                query = query.where(ErrorLog.error_code == error_code_int)
            except ValueError:
                logger.warning(
                    f"Invalid format for error_code_search in count: '{error_code_search}'. Expected an integer. Skipping error code filter."
                )

        count_result = await database.fetch_one(query)
        return count_result[0] if count_result else 0
    except Exception as e:
        logger.exception(f"Failed to count error logs with filters: {str(e)}")
        raise


# New function: get details of a single error log
async def get_error_log_details(log_id: int) -> Optional[Dict[str, Any]]:
    """
    Get detailed information of a single error log by ID

    Args:
        log_id (int): ID of the error log

    Returns:
        Optional[Dict[str, Any]]: dict with the log details, or None if not found
    """
    try:
        query = select(ErrorLog).where(ErrorLog.id == log_id)
        result = await database.fetch_one(query)
        if result:
            # Convert request_msg (JSONB) to a string so it can be returned by the API
            log_dict = dict(result)
            if isinstance(log_dict.get("request_time"), datetime):
                log_dict["request_time"] = ensure_aware_local_datetime(
                    log_dict["request_time"]
                )
            if "request_msg" in log_dict and log_dict["request_msg"] is not None:
                # Make sure None or non-JSON data is handled too
                try:
                    log_dict["request_msg"] = json.dumps(
                        log_dict["request_msg"], ensure_ascii=False, indent=2
                    )
                except TypeError:
                    log_dict["request_msg"] = str(log_dict["request_msg"])
            return log_dict
        else:
            return None
    except Exception as e:
        logger.exception(f"Failed to get error log details for ID {log_id}: {str(e)}")
        raise


# New function: find the closest error log by gemini_key / error_code / time window
async def find_error_log_by_info(
    gemini_key: str,
    timestamp: datetime,
    status_code: Optional[int] = None,
    window_seconds: int = 1,
) -> Optional[Dict[str, Any]]:
    """
    Within the given time window, find the error log closest to timestamp by gemini_key (exact match) and optional status_code.

    Assumes the error log's error_code stores the HTTP status code or an equivalent error code.

    Args:
        gemini_key: full Gemini key string.
        timestamp: target time (UTC or local, consistent with storage).
        status_code: optional error code; if provided, matching it is preferred.
        window_seconds: allowed time deviation window in seconds, default 1 second.

    Returns:
        Optional[Dict[str, Any]]: full details of the best matching error log (same fields as get_error_log_details), or None if not found.
    """
    try:
        target_time = to_naive_local_datetime(timestamp)
        start_time = target_time - timedelta(seconds=window_seconds)
        end_time = target_time + timedelta(seconds=window_seconds)

        base_query = select(ErrorLog).where(
            ErrorLog.gemini_key == gemini_key,
            ErrorLog.request_time >= start_time,
            ErrorLog.request_time <= end_time,
        )

        # If a status code is provided, first try filtering by it
        if status_code is not None:
            query = base_query.where(ErrorLog.error_code == status_code).order_by(
                ErrorLog.request_time.desc()
            )
            candidates = await database.fetch_all(query)
            if not candidates:
                # Fallback: ignore the status code, filter by time window only
                query2 = base_query.order_by(ErrorLog.request_time.desc())
                candidates = await database.fetch_all(query2)
        else:
            query = base_query.order_by(ErrorLog.request_time.desc())
            candidates = await database.fetch_all(query)

        if not candidates:
            return None

        # Pick the one closest to target_time in Python
        def _to_dict(row: Any) -> Dict[str, Any]:
            d = dict(row)
            if isinstance(d.get("request_time"), datetime):
                d["request_time"] = ensure_aware_local_datetime(d["request_time"])
            if "request_msg" in d and d["request_msg"] is not None:
                try:
                    d["request_msg"] = json.dumps(
                        d["request_msg"], ensure_ascii=False, indent=2
                    )
                except TypeError:
                    d["request_msg"] = str(d["request_msg"])
            return d

        best = min(
            candidates,
            key=lambda r: abs(
                (to_naive_local_datetime(r["request_time"]) - target_time).total_seconds()
            ),
        )
        return _to_dict(best)
    except Exception as e:
        logger.exception(
            f"Failed to find error log by info (key=***{gemini_key[-4:] if gemini_key else ''}, code={status_code}, ts={timestamp}, window={window_seconds}s): {str(e)}"
        )
        raise


async def delete_error_logs_by_ids(log_ids: List[int]) -> int:
    """
    Bulk delete error logs by the given list of IDs (async).

    Args:
        log_ids: list of error log IDs to delete.

    Returns:
        int: number of logs actually deleted.
    """
    if not log_ids:
        return 0
    try:
        # Perform the delete using databases
        query = delete(ErrorLog).where(ErrorLog.id.in_(log_ids))
        # execute returns the number of affected rows, but the databases library's execute does not return rowcount directly
        # We would need to query for existence first, or rely on database constraints/triggers (if applicable)
        # Alternatively, we can perform the delete and assume success unless an exception is raised
        # For simplicity, we delete and log it, without returning an exact deleted count
        # If an exact count is needed, run SELECT COUNT(*) first
        await database.execute(query)
        # Note: databases' execute does not return rowcount, so we cannot return the number deleted directly
        # Return the length of log_ids as the attempted delete count, or return 0/1 to indicate the attempt
        logger.info(f"Attempted bulk deletion for error logs with IDs: {log_ids}")
        return len(log_ids)  # Return the number of attempted deletions
    except Exception as e:
        # Database connection or execution error
        logger.error(
            f"Error during bulk deletion of error logs {log_ids}: {e}", exc_info=True
        )
        raise


async def delete_error_log_by_id(log_id: int) -> bool:
    """
    Delete a single error log by ID (async).

    Args:
        log_id: ID of the error log to delete.

    Returns:
        bool: True if deleted successfully, otherwise False.
    """
    try:
        # Check existence first (optional, but more explicit)
        check_query = select(ErrorLog.id).where(ErrorLog.id == log_id)
        exists = await database.fetch_one(check_query)

        if not exists:
            logger.warning(
                f"Attempted to delete non-existent error log with ID: {log_id}"
            )
            return False

        # Perform the delete
        delete_query = delete(ErrorLog).where(ErrorLog.id == log_id)
        await database.execute(delete_query)
        logger.info(f"Successfully deleted error log with ID: {log_id}")
        return True
    except Exception as e:
        logger.error(f"Error deleting error log with ID {log_id}: {e}", exc_info=True)
        raise


async def delete_all_error_logs() -> int:
    """
    Delete all error logs in batches, to avoid timeouts and performance problems with large data volumes.

    Returns:
        int: total number of error logs deleted.
    """
    total_deleted_count = 0
    # SQLite limits the number of SQL parameters (commonly 999); too many parameters in an IN clause raise an error
    # Use 500 throughout, compatible with SQLite/MySQL; expose it in the configuration if necessary
    batch_size = 200

    try:
        while True:
            # 1) Read a batch of IDs to delete, selecting only the ID column for efficiency
            id_query = select(ErrorLog.id).order_by(ErrorLog.id).limit(batch_size)
            rows = await database.fetch_all(id_query)
            if not rows:
                break

            ids = [row["id"] for row in rows]

            # 2) Bulk delete by ID
            delete_query = delete(ErrorLog).where(ErrorLog.id.in_(ids))
            await database.execute(delete_query)

            deleted_in_batch = len(ids)
            total_deleted_count += deleted_in_batch

            logger.debug(f"Deleted a batch of {deleted_in_batch} error logs.")

            # Fewer than a full batch means deletion is complete
            if deleted_in_batch < batch_size:
                break

            # 3) Yield control back to the event loop to avoid hogging it
            await asyncio.sleep(0)

        logger.info(
            f"Successfully deleted all error logs in batches. Total deleted: {total_deleted_count}"
        )
        return total_deleted_count
    except Exception as e:
        logger.error(
            f"Failed to delete all error logs in batches: {str(e)}", exc_info=True
        )
        raise


def _normalize_json_data(data: Any) -> Any:
    """Normalize JSON data for persistence"""
    if data is None:
        return None
    if isinstance(data, (dict, list)):
        return data
    if isinstance(data, str):
        try:
            return json.loads(data)
        except json.JSONDecodeError:
            return {"content": data}
    return {"data": str(data)}


async def cleanup_excess_success_logs(max_records: int = 300) -> None:
    """Clean up successful request logs exceeding the maximum retained count"""
    try:
        # Query the id of the max_records-th row in descending id order
        query = (
            select(SuccessLog.id)
            .order_by(SuccessLog.id.desc())
            .offset(max_records)
            .limit(1)
        )
        cutoff_id = await database.fetch_val(query)
        if cutoff_id is not None:
            del_query = delete(SuccessLog).where(SuccessLog.id <= cutoff_id)
            await database.execute(del_query)
    except Exception as e:
        logger.error(f"Failed to cleanup excess success logs: {e}")


async def add_success_log_detail(
    request_log_id: Optional[int],
    request_time: datetime,
    model_name: Optional[str],
    api_key: Optional[str],
    status_code: int,
    latency_ms: Optional[int],
    request_body: Optional[Any],
    response_body: Optional[Any],
) -> bool:
    """Add a successful request detail and evict beyond the count limit"""
    try:
        req_json = _normalize_json_data(request_body)
        resp_json = _normalize_json_data(response_body)

        success_query = insert(SuccessLog).values(
            request_log_id=request_log_id,
            request_time=request_time,
            model_name=model_name,
            api_key=api_key,
            status_code=status_code,
            latency_ms=latency_ms,
            request_body=req_json,
            response_body=resp_json,
        )
        await database.execute(success_query)

        # Asynchronously clean up excess successful request logs
        asyncio.create_task(
            cleanup_excess_success_logs(settings.SUCCESS_LOG_MAX_RECORDS)
        )
        return True
    except Exception as e:
        logger.error(f"Failed to add success log detail: {e}")
        return False


async def find_success_log_by_info(
    gemini_key: str,
    timestamp: datetime,
    status_code: Optional[int] = None,
    window_seconds: int = 100,
) -> Optional[Dict[str, Any]]:
    """Find the best matching success detail by key and status code within a time window"""
    try:
        target_time = to_naive_local_datetime(timestamp)
        start_time = target_time - timedelta(seconds=window_seconds)
        end_time = target_time + timedelta(seconds=window_seconds)

        base_query = select(SuccessLog).where(
            SuccessLog.api_key == gemini_key,
            SuccessLog.request_time >= start_time,
            SuccessLog.request_time <= end_time,
        )

        if status_code is not None:
            query = base_query.where(SuccessLog.status_code == status_code).order_by(
                SuccessLog.request_time.desc()
            )
            candidates = await database.fetch_all(query)
            if not candidates:
                candidates = await database.fetch_all(
                    base_query.order_by(SuccessLog.request_time.desc())
                )
        else:
            candidates = await database.fetch_all(
                base_query.order_by(SuccessLog.request_time.desc())
            )

        if not candidates:
            return None

        best_match = None
        min_diff = None
        for row in candidates:
            row_dict = dict(row)
            row_dt = row_dict.get("request_time")
            diff = (
                abs((to_naive_local_datetime(row_dt) - target_time).total_seconds())
                if isinstance(row_dt, datetime)
                else float("inf")
            )
            if min_diff is None or diff < min_diff:
                min_diff = diff
                best_match = row_dict

        if best_match:
            if isinstance(best_match.get("request_time"), datetime):
                best_match["request_time"] = format_local_iso(best_match["request_time"])
            if isinstance(best_match.get("request_body"), (dict, list)):
                best_match["request_body"] = json.dumps(
                    best_match["request_body"], ensure_ascii=False, indent=2
                )
            if isinstance(best_match.get("response_body"), (dict, list)):
                best_match["response_body"] = json.dumps(
                    best_match["response_body"], ensure_ascii=False, indent=2
                )

        return best_match
    except Exception as e:
        logger.error(f"Failed to find success log by info: {e}")
        return None


# New function: add a request log
async def add_request_log(
    model_name: Optional[str],
    api_key: Optional[str],
    is_success: bool,
    status_code: Optional[int] = None,
    latency_ms: Optional[int] = None,
    request_time: Optional[datetime] = None,
    request_body: Optional[Any] = None,
    response_body: Optional[Any] = None,
) -> bool:
    """
    Add an API request log

    Args:
        model_name: model name
        api_key: API key used
        is_success: whether the request succeeded
        status_code: API response status code
        latency_ms: request latency (ms)
        request_time: time the request occurred (current time if None)
        request_body: full request body
        response_body: full response body

    Returns:
        bool: whether it was added successfully
    """
    try:
        log_time = request_time if request_time else datetime.now()

        query = insert(RequestLog).values(
            request_time=log_time,
            model_name=model_name,
            api_key=api_key,
            is_success=is_success,
            status_code=status_code,
            latency_ms=latency_ms,
        )
        request_log_id = await database.execute(query)

        # If the request succeeded and detail saving is enabled, record the request and response bodies
        if (
            is_success
            and settings.RECORD_SUCCESS_LOG_DETAIL_ENABLED
            and (request_body is not None or response_body is not None)
        ):
            await add_success_log_detail(
                request_log_id=request_log_id,
                request_time=log_time,
                model_name=model_name,
                api_key=api_key,
                status_code=status_code or 200,
                latency_ms=latency_ms,
                request_body=request_body,
                response_body=response_body,
            )

        return True
    except Exception as e:
        logger.error(f"Failed to add request log: {str(e)}")
        return False


# ==================== File record functions ====================


async def create_file_record(
    name: str,
    mime_type: str,
    size_bytes: int,
    api_key: str,
    uri: str,
    create_time: datetime,
    update_time: datetime,
    expiration_time: datetime,
    state: FileState = FileState.PROCESSING,
    display_name: Optional[str] = None,
    sha256_hash: Optional[str] = None,
    upload_url: Optional[str] = None,
    user_token: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a file record

    Args:
        name: file name (format: files/{file_id})
        mime_type: MIME type
        size_bytes: file size (bytes)
        api_key: API key used for upload
        uri: file access URI
        create_time: creation time
        update_time: update time
        expiration_time: expiration time
        display_name: display name
        sha256_hash: SHA256 hash
        upload_url: temporary upload URL
        user_token: token of the uploading user

    Returns:
        Dict[str, Any]: the created file record
    """
    try:
        query = insert(FileRecord).values(
            name=name,
            display_name=display_name,
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256_hash=sha256_hash,
            state=state,
            create_time=create_time,
            update_time=update_time,
            expiration_time=expiration_time,
            uri=uri,
            api_key=api_key,
            upload_url=upload_url,
            user_token=user_token,
        )
        await database.execute(query)

        # Return the created record
        return await get_file_record_by_name(name)
    except Exception as e:
        logger.error(f"Failed to create file record: {str(e)}")
        raise


async def get_file_record_by_name(name: str) -> Optional[Dict[str, Any]]:
    """
    Get a file record by file name

    Args:
        name: file name (format: files/{file_id})

    Returns:
        Optional[Dict[str, Any]]: the file record, or None if it does not exist
    """
    try:
        query = select(FileRecord).where(FileRecord.name == name)
        result = await database.fetch_one(query)
        return dict(result) if result else None
    except Exception as e:
        logger.error(f"Failed to get file record by name {name}: {str(e)}")
        raise


async def update_file_record_state(
    file_name: str,
    state: FileState,
    update_time: Optional[datetime] = None,
    upload_completed: Optional[datetime] = None,
    sha256_hash: Optional[str] = None,
) -> bool:
    """
    Update the state of a file record

    Args:
        file_name: file name
        state: new state
        update_time: update time
        upload_completed: upload completion time
        sha256_hash: SHA256 hash

    Returns:
        bool: whether the update succeeded
    """
    try:
        values = {"state": state}
        if update_time:
            values["update_time"] = update_time
        if upload_completed:
            values["upload_completed"] = upload_completed
        if sha256_hash:
            values["sha256_hash"] = sha256_hash

        query = update(FileRecord).where(FileRecord.name == file_name).values(**values)
        result = await database.execute(query)

        if result:
            logger.info(f"Updated file record state for {file_name} to {state}")
            return True

        logger.warning(f"File record not found for update: {file_name}")
        return False
    except Exception as e:
        logger.error(f"Failed to update file record state: {str(e)}")
        return False


async def list_file_records(
    user_token: Optional[str] = None,
    api_key: Optional[str] = None,
    page_size: int = 10,
    page_token: Optional[str] = None,
) -> tuple[List[Dict[str, Any]], Optional[str]]:
    """
    List file records

    Args:
        user_token: user token (if provided, only return that user's files)
        api_key: API key (if provided, only return files that used this key)
        page_size: page size
        page_token: page token (offset)

    Returns:
        tuple[List[Dict[str, Any]], Optional[str]]: (file list, next page token)
    """
    try:
        logger.debug(
            f"list_file_records called with page_size={page_size}, page_token={page_token}"
        )
        query = select(FileRecord).where(
            FileRecord.expiration_time > datetime.now(timezone.utc)
        )

        if user_token:
            query = query.where(FileRecord.user_token == user_token)
        if api_key:
            query = query.where(FileRecord.api_key == api_key)

        # Paginate using an offset
        offset = 0
        if page_token:
            try:
                offset = int(page_token)
            except ValueError:
                logger.warning(f"Invalid page token: {page_token}")
                offset = 0

        # Sort ascending by ID, using OFFSET and LIMIT
        query = query.order_by(FileRecord.id).offset(offset).limit(page_size + 1)

        results = await database.fetch_all(query)

        logger.debug(f"Query returned {len(results)} records")
        if results:
            logger.debug(
                f"First record ID: {results[0]['id']}, Last record ID: {results[-1]['id']}"
            )

        # Handle pagination
        has_next = len(results) > page_size
        if has_next:
            results = results[:page_size]
            # The next page offset is the current offset plus the number of records returned on this page
            next_offset = offset + page_size
            next_page_token = str(next_offset)
            logger.debug(
                f"Has next page, offset={offset}, page_size={page_size}, next_page_token={next_page_token}"
            )
        else:
            next_page_token = None
            logger.debug(f"No next page, returning {len(results)} results")

        return [dict(row) for row in results], next_page_token
    except Exception as e:
        logger.error(f"Failed to list file records: {str(e)}")
        raise


async def delete_file_record(name: str) -> bool:
    """
    Delete a file record

    Args:
        name: file name

    Returns:
        bool: whether the deletion succeeded
    """
    try:
        query = delete(FileRecord).where(FileRecord.name == name)
        await database.execute(query)
        return True
    except Exception as e:
        logger.error(f"Failed to delete file record: {str(e)}")
        return False


async def delete_expired_file_records() -> List[Dict[str, Any]]:
    """
    Delete expired file records

    Returns:
        List[Dict[str, Any]]: list of deleted records
    """
    try:
        # First fetch the records to delete
        query = select(FileRecord).where(
            FileRecord.expiration_time <= datetime.now(timezone.utc)
        )
        expired_records = await database.fetch_all(query)

        if not expired_records:
            return []

        # Perform the delete
        delete_query = delete(FileRecord).where(
            FileRecord.expiration_time <= datetime.now(timezone.utc)
        )
        await database.execute(delete_query)

        logger.info(f"Deleted {len(expired_records)} expired file records")
        return [dict(record) for record in expired_records]
    except Exception as e:
        logger.error(f"Failed to delete expired file records: {str(e)}")
        raise


async def get_file_api_key(name: str) -> Optional[str]:
    """
    Get the API key associated with a file

    Args:
        name: file name

    Returns:
        Optional[str]: the API key, or None if the file does not exist or has expired
    """
    try:
        query = select(FileRecord.api_key).where(
            (FileRecord.name == name)
            & (FileRecord.expiration_time > datetime.now(timezone.utc))
        )
        result = await database.fetch_one(query)
        return result["api_key"] if result else None
    except Exception as e:
        logger.error(f"Failed to get file API key: {str(e)}")
        raise
