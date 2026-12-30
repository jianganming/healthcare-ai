from typing import Any  # Optional、Literal 未使用，已注释掉

def ok(data: Any = None, message: str = "操作成功") -> dict:
    return {"success": True, "data": data, "message": message, "error": None}

# 未使用：项目成功响应统一走 ok()，失败由异常处理器或 HTTPException 处理。
# def fail(message: str, error: Optional[str] = None) -> dict:
#     return {"success": False, "data": None, "message": message, "error": error or message}


