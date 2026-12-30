# records.py 接口调用流程文档

对应文件：`backend/api/routers/records.py`，病历管理模块，路由前缀 `/api/records`。

查询/更新直接走 `HospitalRepository`；新建病历走 `HospitalService` 业务层。
两者由 `Depends(...)` 参数注入（图中不画）；仓储实现位于 `backend/repositories/medical_records.py`；`ValueError` 转 400。

---

## 1. GET /api/records —— 病历分页列表

```mermaid
flowchart TD
    A["GET /api/records<br/>list_records()<br/>病历列表接口入口"] --> B["repository.page_records()<br/>转发到 medical_records.py 的 page_records()"]
    B --> C["_build_record_filters()<br/>按关键字构建筛选条件<br/>（患者名/医生/诊断/编号）"]
    B --> D["_count_records()<br/>查过滤后的总条数"]
    B --> E["_page_record_rows()<br/>查当前页病历数据<br/>按 record_id 倒序分页"]
    B --> F["_record_summary()<br/>标量子查询<br/>总量/患者数/医生数/已诊断"]
    B --> G["_record_page_result()<br/>组装分页返回结构"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 查询参数解析为 `RecordPageQuery`（关键字、页码、每页条数）。
2. `page_records()` 按关键字（患者名/医生/诊断/编号模糊匹配）构建条件，依次查总条数、当前页、四项统计摘要。
3. 组装分页结构后由 `ok()` 包装返回。

---

## 2. POST /api/records —— 新建病历

```mermaid
flowchart TD
    A["POST /api/records<br/>create_record()<br/>新建病历接口入口"] --> B["service.create_record()<br/>病历业务流程"]
    B --> C["repository.create_record()<br/>转发到 medical_records.py"]
    C --> D["hr.get_patient()<br/>按患者编号读取主档"]
    D --> E{"患者存在？"}
    E -- 否 --> F["raise ValueError<br/>→ HTTPException(400)<br/>患者不存在"]
    E -- 是 --> G["组装写入值<br/>白名单字段 + 患者姓名 + 当日日期"]
    G --> H["hr._insert('medical_records')<br/>事务内插入并回读"]
    H --> I["UPDATE patients<br/>患者状态改为已接诊"]
    I --> J["repository.save_audit()<br/>MongoDB 审计日志<br/>record.created"]
    J --> K["ok()<br/>统一成功响应包装<br/>提示「病历保存成功」"]
```

**代码运行过程：**

1. 请求体解析为 `RecordCreate`，转字典（参数转换，图中不画）。
2. 业务层调用 `repository.create_record()`（medical_records.py）：先 `hr.get_patient()` 校验患者存在（否则 `ValueError` → 400）。
3. 按白名单字段组装病历值，附患者姓名与当日就诊日期，事务内 `hr._insert()` 插入病历。
4. 同事务内 UPDATE 患者状态为「已接诊」，回到业务层后 `repository.save_audit()` 写审计日志（record.created，操作者为医生或 system）。
5. 由 `ok()` 包装，提示「病历保存成功」。

---

## 3. GET /api/records/{record_id} —— 病历详情

```mermaid
flowchart TD
    A["GET /api/records/{record_id}<br/>get_record()<br/>病历详情接口入口"] --> B["repository.get_record()<br/>转发到 medical_records.py 的 get_record()"]
    B --> C["conn.execute()<br/>SELECT * FROM medical_records WHERE record_id"]
    C --> D{"查到病历？"}
    D -- 否 --> E["raise HTTPException(404)<br/>病历不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.get_record()` 按编号参数化查询，查不到抛 404，否则由 `ok()` 包装返回。

---

## 4. PUT /api/records/{record_id} —— 更新病历

```mermaid
flowchart TD
    A["PUT /api/records/{record_id}<br/>update_record()<br/>病历更新接口入口"] --> B["repository.update_record()<br/>转发到 medical_records.py"]
    B --> C["hr._columns('medical_records')<br/>按表结构筛选有效字段"]
    C --> D{"有有效字段？"}
    D -- 否 --> E["hr.get_record()<br/>直接返回当前病历"]
    D -- 是 --> F["事务内 hr._update()<br/>UPDATE 并回读记录"]
    F --> G{"查到病历？"}
    G -- 否 --> H["raise HTTPException(404)<br/>病历不存在"]
    G -- 是 --> I["ok()<br/>统一成功响应包装<br/>提示「病历已更新」"]
```

**代码运行过程：**

1. 请求体解析为 `RecordUpdate`，`model_dump(exclude_unset=True)` 只取实际提交的字段（参数转换，图中不画）。
2. 仓储层先用 `hr._columns()` 按真实表结构筛选合法字段；无有效字段直接回读返回当前病历。
3. 有修改则在事务内 `hr._update()` 更新并回读；查不到抛 404，成功由 `ok()` 包装，提示「病历已更新」。
