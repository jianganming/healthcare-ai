from typing import Optional

from sqlalchemy import text
from backend.repositories.hospital import HospitalRepository, row_dict


def find_user(hr: HospitalRepository, username: str, password: Optional[str] = None) -> Optional[dict]:
    query = "SELECT user_id, username, role, name FROM users WHERE username = :username"
    params = {"username": username}
    # 显式传入密码才加入密码条件；仅查询账号时不校验密码。
    if password is not None:
        query = query + " AND password = :password"
        params["password"] = password

    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行预先构造的 SQL，并绑定参数值。
        row = conn.execute(text(query), params).fetchone()
    # 查到记录才转为字典，未命中返回 None。
    # 把数据库 Row 转为可序列化字典。
    return {**row_dict(row), "user_id": str(row._mapping["user_id"])} if row else None


def list_users(hr: HospitalRepository) -> list[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        rows = conn.execute(text("SELECT user_id, username, role, name FROM users ORDER BY user_id")).fetchall()
    # 逐条整理查询记录，返回页面可用的数据。
    # 把数据库 Row 转为可序列化字典。
    return [{**row_dict(row), "user_id": str(row._mapping["user_id"])} for row in rows]


# 查重与规则校验：账号存在性、至少保留一个管理员、新建时用户名查重。
def _check_user_rules(conn, users: list, data: dict, user_id: Optional[str], existing: Optional[dict]) -> None:
    # 更新时账号必须已存在。
    if user_id is not None and not existing:
        raise ValueError("账号不存在")
    # 降级最后一个管理员时拒绝保存。
    if existing and existing["role"] == "admin" and data["role"] != "admin":
        if sum(u["role"] == "admin" for u in users) <= 1:
            raise ValueError("至少保留一个管理员账号")
    # 新建时校验用户名是否重复。
    if user_id is None:
        if conn.execute(text("SELECT 1 FROM users WHERE username = :username"),
                        {"username": data["username"]}).first():
            raise ValueError("账号名称已存在")

# 字段裁剪：只保留用户名、角色、姓名并将用户 ID 转为字符串。
def _trim_user_result(saved: dict) -> dict:
    return {**{k: saved[k] for k in ("username", "role", "name")}, "user_id": str(saved["user_id"])}

# 新建用户记录。
def _insert_user(conn, hr: HospitalRepository, data: dict) -> dict:
    return hr._insert(conn, "users", "user_id", data)

# 更新用户记录。
def _update_user(conn, hr: HospitalRepository, data: dict, user_id: str) -> dict:
    data['user_id'] = user_id
    return hr._update(conn, "users", "user_id", data)

def save_user(hr: HospitalRepository, data: dict, user_id: Optional[str] = None) -> dict:
    with hr.engine.begin() as conn:
        users = [row_dict(row) for row in conn.execute(text("SELECT user_id, username, role, name FROM users"))]
        existing = next((u for u in users if str(u["user_id"]) == str(user_id)),
                        None) if user_id is not None else None
        # 查重与规则校验（至少保留一个管理员等）。
        _check_user_rules(conn, users, data, user_id, existing)
        # 新建或更新用户记录。
        if user_id is None:
            saved = _insert_user(conn, hr, data)
        else:
            saved = _update_user(conn, hr, data, user_id)
    # 字段裁剪后返回。
    return _trim_user_result(saved)


def delete_user(hr: HospitalRepository, user_id: str) -> bool:
    with hr.engine.begin() as conn:
        users = [row_dict(row) for row in conn.execute(text("SELECT user_id, role FROM users"))]
        user = next((u for u in users if str(u["user_id"]) == str(user_id)), None)
        if not user:
            return False
        if user["role"] == "admin" and sum(u["role"] == "admin" for u in users) <= 1:
            raise ValueError("不能删除最后一个管理员账号")
        conn.execute(text("DELETE FROM users WHERE user_id = :id"), {"id": user["user_id"]})
    return True
