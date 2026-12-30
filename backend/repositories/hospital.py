from datetime import datetime
from typing import Any, Optional  # Literal 未使用，已注释掉
# from contextlib import contextmanager  # 未使用
# from hashlib import sha256  # 未使用
from uuid import uuid4
from sqlalchemy import Integer, inspect, text
from sqlalchemy.engine import Engine
from backend.core.database import get_mongo_database, get_mysql_engine


# 避免接口和业务层依赖数据库驱动专用对象。
def row_dict(row: Any) -> dict:
    return dict(row._mapping)

def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def parse_json(value: Optional[str], default: Any) -> Any:
    # 字段为空时使用默认值，不尝试解析 JSON。
    if not value:
        return default
    try:
        import json

        return json.loads(value)
    # 无法解析床位 JSON 时返回调用方提供的默认值。
    except (TypeError, ValueError):
        return default

# 表结构进程级缓存：键为表名，首次加载后复用，
# 避免一次插入/更新触发多次 get_table_names/get_columns 元数据往返。
_TABLE_COLUMNS_CACHE: dict[str, dict] = {}

#这个类专门来操作数据库
class HospitalRepository:

    #获取数据库连接
    def __init__(self, engine: Optional[Engine] = None, mongo_db=None):
        self.engine = engine or get_mysql_engine()
        self.mongo = mongo_db or get_mongo_database()

    #获取所有的表名称
    def _get_table_name(self):
        #inspect操作DDL语句的
        return inspect(self.engine).get_table_names()

    #根据表名获取表的字段信息
    def _columns(self, table: str) -> dict:
        # 命中进程级缓存时直接复用，仅在首次加载时访问数据库元数据。
        columns = _TABLE_COLUMNS_CACHE.get(table)
        if columns is None:
            tables = self._get_table_name()
            if table not in tables:
                raise ValueError("不支持的数据表")
            columns = {column['name']:column for column in inspect(self.engine).get_columns(table)}
            # 首次加载后写入缓存，后续插入/更新与 data_contract 均直接复用。
            _TABLE_COLUMNS_CACHE[table] = columns
        return columns

    def _checked_values(self,  table: str,data: dict) -> dict:
        columns = self._columns(table)
        values = {}
        for name, value in data.items():
            if name not in columns:
                if value not in (None, ""):
                    raise ValueError(f"当前数据库缺少 {table}.{name} 字段，请核对表结构；本次未保存")
                continue
            limit = getattr(columns[name]["type"], "length", None)
            if limit and isinstance(value, str) and len(value) > limit:
                raise ValueError(f"{name} 最多允许 {limit} 个字符；本次未保存")
            values[name] = value
        return values


    def _insert(self, conn,table: str, primary_key: str, data: dict) -> dict:
        columns = self._columns(table)
        #拿到主键的信息
        column = columns[primary_key]
        values = dict(data)
        if isinstance(column["type"], Integer):
            if not column.get("autoincrement"):
                raise ValueError(f"{table}.{primary_key} 尚未启用自增，请核对主键定义")
        else:
            values[primary_key] = uuid4().hex
        # 核对字段是否存在及长度是否超限。
        values = self._checked_values(table, values)
        # 按同一字段顺序生成列名与参数占位符。
        names = ", ".join(f"`{name}`" for name in values)
        # 按同一字段顺序生成列名与参数占位符。
        params = ", ".join(f":{name}" for name in values)
        sql = f"INSERT INTO `{table}` ({names}) VALUES ({params})"

        result =conn.execute(text(sql), values)
        identifier = values.get(primary_key, result.lastrowid)

        row = conn.execute(text(f"SELECT * FROM `{table}` WHERE `{primary_key}` = :id"), {"id": identifier}).one()
        return row_dict(row)

        # 返回 self.mongo.name，便于发现配置到了错误逻辑库。

    def _update(self, conn, table: str, primary_key: str, data: dict) -> dict:
        values = dict(data)
        # 主键的值
        identifier = values[primary_key]
        if identifier == None:
            raise Exception("主键值不能为空")
        del values[primary_key]
        # 核对字段是否存在及长度是否超限。
        values = self._checked_values(table, values)
        if values:
            assignments = ", ".join(f"`{key}` = :{key}" for key in values)
            conn.execute(text(f"UPDATE {table} SET {assignments} WHERE {primary_key} = :id"),
                         {**values, "id": identifier})
        # 执行参数化查询，读取当前连接可见的数据。
        row = conn.execute(text(f"SELECT * FROM `{table}` WHERE `{primary_key}` = :id"), {"id": identifier}).one()
        # 把数据库 Row 转为可序列化字典。
        return row_dict(row)

    def _count(self, table: str) -> int:
        # 从连接池借用连接，退出范围后归还。
        with self.engine.connect() as conn:
            # 执行参数化查询，读取当前连接可见的数据。
            return int(conn.execute(text(f"SELECT COUNT(*) FROM `{table}`")).scalar_one())

    def mongo_health(self) -> dict:
        self.mongo.command("ping")
        return {"ok": True, "database": self.mongo.name}

    # scalar_one() 取出唯一标量；database 用于核对是否选中 medical_assistant。
    def mysql_health(self) -> dict:
        # 从连接池借用连接，退出范围后归还。
        with self.engine.connect() as conn:
            # 执行参数化查询，读取当前连接可见的数据。
            value = conn.execute(text("SELECT 1")).scalar_one()
        return {"ok": value == 1, "database": self.engine.url.database}

    # MySQL 失败不会阻止继续检查 MongoDB；最外层 ok 要求二者都正常。
    def health(self) -> dict:
        result = {"mysql": {"ok": False}, "mongodb": {"ok": False}}
        try:
            # 执行 MySQL 连通检查。
            result["mysql"] = self.mysql_health()
        # 保留该数据库的失败原因，继续汇总另一数据库的状态。
        except Exception as exc:
            result["mysql"] = {"ok": False, "error": str(exc)}
        try:
            # 执行 MongoDB ping。
            result["mongodb"] = self.mongo_health()
        # 保留该数据库的失败原因，继续汇总另一数据库的状态。
        except Exception as exc:
            result["mongodb"] = {"ok": False, "error": str(exc)}
        result["ok"] = result["mysql"]["ok"] and result["mongodb"]["ok"]
        return result

    def get_patient(self, patient_id: int) -> Optional[dict]:
        from backend.repositories.patient import get_patient
        return get_patient(self,patient_id)

    def list_patients(self, keyword: str = "", department: str = "", status: str = "") -> list[dict]:
        from backend.repositories.patient import list_patients
        return list_patients(self,keyword,department,status)

    def page_patients(self, keyword: str = "", department: str = "", status: str = "", page: int = 1, page_size: int = 10) -> dict:
        from backend.repositories.patient import page_patients
        return page_patients(self, keyword, department, status, page, page_size)

    def create_patient(self, data: dict) -> dict:
        from backend.repositories.patient import create_patient
        return create_patient(self, data)

    def update_patient(self, patient_id: int, data: dict) -> Optional[dict]:
        data["id"]=patient_id
        with self.engine.begin() as conn:
            return self._update(conn,"patients","id",data)

    def delete_patient(self, patient_id: int) -> bool:
        from backend.repositories.patient import delete_patient
        return delete_patient(self,patient_id)

    def patient_stats(self) -> dict:
        from backend.repositories.patient import patient_stats
        return patient_stats(self)

    def get_staff(self, staff_id: int) -> Optional[dict]:
        from backend.repositories.staff import get_staff
        return get_staff(self, staff_id)

    def list_staff(self, department: str = "", keyword: str = "") -> list[dict]:
        from backend.repositories.staff import list_staff
        return list_staff(self, department, keyword)

    def page_staff(self, keyword: str = "", department: str = "", page: int = 1, page_size: int = 10) -> dict:
        from backend.repositories.staff import page_staff
        return page_staff(self, keyword, department, page, page_size)

    def list_doctors(self) -> list[dict]:
        from backend.repositories.staff import list_doctors
        return list_doctors(self)

    def create_staff(self, data: dict) -> dict:
        from backend.repositories.staff import create_staff
        return create_staff(self, data)

    def update_staff(self, staff_id: int, data: dict) -> Optional[dict]:
        from backend.repositories.staff import update_staff
        return update_staff(self, staff_id, data)

    def delete_staff(self, staff_id: int) -> bool:
        from backend.repositories.staff import delete_staff
        return delete_staff(self, staff_id)


    def find_user(self, username: str, password: Optional[str] = None) -> Optional[dict]:
        from backend.repositories.user import find_user
        return find_user(self, username, password)

    def list_users(self) -> list[dict]:
        from backend.repositories.user import list_users
        return list_users(self)

    def save_user(self, data: dict, user_id: Optional[str] = None) -> dict:
        from backend.repositories.user import save_user
        return save_user(self, data, user_id)

    def delete_user(self, user_id: str) -> bool:
        from backend.repositories.user import delete_user
        return delete_user(self, user_id)

    def data_contract(self) -> dict:
        patients = self._columns( "patients")
        registration = self._columns( "registrations")
        return {"patient_contact_fields": [name for name in ("phone", "id_card") if name in patients],
                "symptoms_max_length": min(500, getattr(registration["symptoms"]["type"], "length", None) or 500)}

    def get_registration(self, reg_id: int) -> Optional[dict]:
        from backend.repositories.registration import get_registration
        return get_registration(self,reg_id)

    def list_queue(
            self,
            department: str = "",
            status: str = "",
            patient_id: Optional[int] = None,
            limit: Optional[int] = None,
    ) -> list[dict]:
        from backend.repositories.registration import list_queue
        return list_queue(self,department,status,patient_id,limit)

    def page_registrations(self, keyword: str = "", department: str = "", status: str = "", page: int = 1, page_size: int = 10) -> dict:
        from backend.repositories.registration import page_registrations
        return page_registrations(self, keyword, department, status, page, page_size)

    def create_registration(self, data: dict) -> dict:
        from backend.repositories.registration import create_registration
        return create_registration(self,data)

    def update_registration(self, reg_id: int, data: dict) -> Optional[dict]:
        from backend.repositories.registration import update_registration
        return update_registration(self,reg_id,data)

    def delete_registration(self, reg_id: int) -> bool:
        # 更新挂号记录并处理结束后的患者状态。
        return self.update_registration(reg_id, {"status": "已取消"}) is not None

    def call_next(self, department: str = "") -> Optional[dict]:
        from backend.repositories.registration import call_next
        return call_next(self,department)

    def save_audit(self, action: str, operator: str, detail: dict) -> None:
        # 向 MongoDB 写入本次过程记录。
        # 生成审计记录使用的时间文本。
        self.mongo["audit_logs"].insert_one(
            {"action": action, "operator": operator, "detail": detail, "created_at": now_text()}
        )

    def get_record(self, record_id: int) -> Optional[dict]:
        from backend.repositories.medical_records import get_record
        return get_record(self,record_id)

    def list_records(self, patient_id: Optional[int] = None) -> list[dict]:
        from backend.repositories.medical_records import  list_records
        return list_records(self,patient_id)

    def page_records(self, keyword: str = "", page: int = 1, page_size: int = 10) -> dict:
        from backend.repositories.medical_records import page_records
        return page_records(self, keyword, page, page_size)

    def create_record(self, data: dict) -> dict:
        from backend.repositories.medical_records import create_record
        return create_record(self,data)

    def update_record(self, record_id: int, data: dict) -> Optional[dict]:
        from backend.repositories.medical_records import update_record
        return update_record(self,record_id,data)

    def get_order(self, order_id: int) -> Optional[dict]:
        from backend.repositories.orders import get_order
        return get_order(self,order_id)

    def list_orders(self, patient_id: Optional[int] = None, status: str = "") -> list[dict]:
        from backend.repositories.orders import list_orders
        return list_orders(self,patient_id,status)

    def page_orders(self, keyword: str = "", status: str = "", page: int = 1, page_size: int = 10) -> dict:
        from backend.repositories.orders import page_orders
        return page_orders(self, keyword, status, page, page_size)

    def create_order(self, data: dict) -> dict:
        from backend.repositories.orders import create_order
        return create_order(self,data)

    def update_order_status(self, order_id: int, status: str) -> Optional[dict]:
        from backend.repositories.orders import update_order_status
        return update_order_status(self,order_id, status)

    def edit_order(self, order_id: int, data: dict) -> Optional[dict]:
        from backend.repositories.orders import edit_order
        return edit_order(self,order_id,data)

    def list_wards(self) -> list[dict]:
        from backend.repositories.wards import list_wards
        return list_wards(self)

    def create_ward(self, data: dict) -> dict:
        from backend.repositories.wards import create_ward
        return create_ward(self,data)

    def update_ward(self, ward_id: int, beds: list[dict]) -> Optional[dict]:
        from backend.repositories.wards import update_ward
        return update_ward(self,ward_id,beds)

    def edit_ward(self, ward_id: int, data: dict) -> Optional[dict]:
        from backend.repositories.wards import edit_ward
        return edit_ward(self,ward_id, data)

    def delete_ward(self, ward_id: int) -> bool:
        from backend.repositories.wards import delete_ward
        return delete_ward(self,ward_id)

    def dashboard_summary(self) -> dict:
        # 单次连接内一条 SQL 用标量子查询完成全部计数，避免多次借还连接与全表拉取。
        sql = """
            SELECT
              (SELECT COUNT(*) FROM patients) AS patients,
              (SELECT COUNT(*) FROM staff) AS staff,
              (SELECT COUNT(*) FROM registrations) AS registrations,
              (SELECT COUNT(*) FROM medical_records) AS records,
              (SELECT COUNT(*) FROM orders) AS orders,
              (SELECT COUNT(*) FROM wards) AS wards,
              (SELECT COUNT(*) FROM registrations WHERE status = '待叫号') AS pending_queue,
              (SELECT COUNT(*) FROM orders WHERE status = '待审核') AS pending_orders
        """
        # 从连接池借用连接，退出范围后归还。
        with self.engine.connect() as conn:
            row = conn.execute(text(sql)).one()
        # 把数据库 Row 转为可序列化字典，键与原实现逐一对应，值保持整数。
        return {key: int(value) for key, value in row._mapping.items()}

    def save_ai_run(self, run: dict) -> None:
        # 向 MongoDB 写入本次过程记录。
        self.mongo["ai_runs"].insert_one(run)

    # 未使用：AI 运行记录只写入不读取，没有调用方。
    # def get_ai_run(self, run_id: str) -> Optional[dict]:
    #     # 读取单条 MongoDB 记录并排除内部 _id。
    #     return self.mongo["ai_runs"].find_one({"run_id": run_id}, {"_id": 0})

    # 会话 upsert：更新会话上下文并把最新消息压入滑动窗口。
    def _upsert_session(self, session_id: str, message: dict, context: dict) -> None:
        collection = self.mongo["ai_sessions"]
        # 更新 MongoDB 中的会话或审核记录。
        # 生成审计记录使用的时间文本。
        collection.update_one(
            {"session_id": session_id},
            {
                "$set": {"updated_at": now_text(), **context},
                "$setOnInsert": {"session_id": session_id, "created_at": now_text()},
                "$push": {"messages": {"$each": [message], "$slice": -12}},
            },
            upsert=True,
        )

    # 消息归档：把同一消息另存到全局消息集合。
    def _insert_chat_message(self, session_id: str, message: dict) -> None:
        # 向 MongoDB 写入本次过程记录。
        self.mongo["chat_messages"].insert_one({"session_id": session_id, **message})

    def save_session(self, session_id: str, message: dict, context: dict) -> None:
        # 先 upsert 会话，再归档消息，保持两集合写入顺序。
        self._upsert_session(session_id, message, context)
        self._insert_chat_message(session_id, message)

    def get_session(self, session_id: str) -> dict:
        # 读取单条 MongoDB 记录并排除内部 _id。
        result = self.mongo["ai_sessions"].find_one({"session_id": session_id}, {"_id": 0})
        return result or {"session_id": session_id, "messages": []}

    def save_order_review(self, review: dict) -> None:
        # PyMongo adds _id to the supplied dict; keep ObjectId out of the API result.
        # 向 MongoDB 写入本次过程记录。
        self.mongo["order_reviews"].insert_one(dict(review))

    def list_order_reviews(self, status: str = "") -> list[dict]:
        # 仅在提供状态筛选时收窄查询范围。
        query = {"status": status} if status else {}
        # 按条件读取 MongoDB 过程记录。
        return list(self.mongo["order_reviews"].find(query, {"_id": 0}).sort("created_at", -1))

    def get_order_review(self, review_id: str) -> Optional[dict]:
        # 读取单条 MongoDB 记录并排除内部 _id。
        return self.mongo["order_reviews"].find_one({"review_id": review_id}, {"_id": 0})

    # 读取审核记录并做幂等与快照校验，校验通过返回审核与医嘱数据。
    def _load_and_check_review(self, review_id: str) -> Optional[tuple]:
        # 读取指定审核建议。
        review = self.get_order_review(review_id)
        # 未取得所需业务记录时提前结束，避免继续访问空对象。
        if not review:
            return None
        # 已经决定的审核不再重复处理。
        if review.get("status") in {"已通过", "已驳回"}:
            raise ValueError("该审核记录已经处理，请刷新列表")
        # 读取数据库中的医嘱原文与当前状态。
        order = self.get_order(review["order_id"])
        # 此分支拒绝继续处理：原医嘱已不处于待审核状态，请刷新列表。
        if not order or order["status"] != "待审核":
            raise ValueError("原医嘱已不处于待审核状态，请刷新列表")
        # 提取医嘱正文、类型和医生形成快照。
        current_snapshot = {key: order.get(key) for key in ("content", "order_type", "doctor")}
        # 此分支拒绝继续处理：医嘱内容、类型或医生已修改，或审核缺少版本信息，请重新分析后作出决定。
        if review.get("order_snapshot") != current_snapshot:
            raise ValueError("医嘱内容、类型或医生已修改，或审核缺少版本信息，请重新分析后作出决定")
        return review, order

    # 将人工批准与驳回映射为对应审核状态。
    @staticmethod
    def _review_status_for(decision: dict) -> str:
        return "已通过" if decision["decision"] == "approved" else "已驳回"

    # 落库：先更新审核记录，再按允许的状态转换更新医嘱。
    def _persist_review_decision(self, review_id: str, order_id: int, decision: dict, status: str) -> None:
        # 更新 MongoDB 中的会话或审核记录。
        # 生成审计记录使用的时间文本。
        self.mongo["order_reviews"].update_one(
            {"review_id": review_id},
            {"$set": {**decision, "status": status, "reviewed_at": now_text()}},
        )
        # 按允许的状态转换更新医嘱。
        # 只有人工批准才将医嘱推进到已审核。
        self.update_order_status(order_id, "已审核" if status == "已通过" else "已驳回")

    def decide_order_review(self, review_id: str, decision: dict) -> Optional[dict]:
        # 读取审核记录并完成幂等校验与快照比对。
        checked = self._load_and_check_review(review_id)
        # 未取得审核记录时直接返回，不涉及落库。
        if not checked:
            return None
        review, order = checked
        # 将人工决定映射为审核状态。
        status = self._review_status_for(decision)
        # 先写审核记录，后联动更新医嘱状态。
        self._persist_review_decision(review_id, order["order_id"], decision, status)
        # 读取指定审核建议。
        return self.get_order_review(review_id)

    def list_audits(self, limit: int = 50) -> list[dict]:
        # 按条件读取 MongoDB 过程记录。
        return list(self.mongo["audit_logs"].find({}, {"_id": 0}).sort("created_at", -1).limit(limit))

    # 未使用：任务列表只有 list_tasks 读取，没有写入调用方。
    # def save_task(self, task: dict) -> None:
    #     # 向 MongoDB 写入本次过程记录。
    #     self.mongo["tasks"].insert_one(task)

    def list_tasks(self, status: str = "") -> list[dict]:
        # 仅在提供状态筛选时收窄查询范围。
        query = {"status": status} if status else {}
        # 按条件读取 MongoDB 过程记录。
        return list(self.mongo["tasks"].find(query, {"_id": 0}).sort("created_at", -1))



# 未使用：本地调试残留代码，应用运行时不执行。
# if __name__ == "__main__":
#     hr = HospitalRepository()
#     data = {"diagnosis":"test"}
#     print(hr.update_record(6,data))