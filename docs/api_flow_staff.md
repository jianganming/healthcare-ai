# staff.py 接口调用流程文档

对应文件：`backend/api/routers/staff.py`，医护人员模块，路由前缀 `/api/staff`。

`HospitalRepository` 由 `Depends(get_repository)` 参数注入（图中不画）。仓储方法大多转发到
`backend/repositories/staff.py` 中的同名函数；写入类操作最终经 `HospitalRepository._insert()` / `_update()` 完成。

---

## 1. GET /api/staff —— 医护分页列表

```mermaid
flowchart TD
    A["GET /api/staff<br/>list_staff()<br/>医护列表接口入口"] --> B["repository.page_staff()<br/>转发到 staff.py 的 page_staff()"]
    B --> C["_build_staff_filters()<br/>构建筛选条件与参数"]
    B --> D["_count_staff()<br/>查过滤后的总条数"]
    B --> E["_page_staff_rows()<br/>查当前页医护数据<br/>LIMIT/OFFSET 分页"]
    B --> F["_staff_summary()<br/>标量子查询统计<br/>总量/科室数/医生/护士"]
    B --> G["_staff_page_result()<br/>组装分页返回结构"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 查询参数解析为 `StaffPageQuery`（关键字、科室、页码、每页条数）。
2. `page_staff()` 用 `_build_staff_filters()` 构建 WHERE，再依次 `_count_staff()`、`_page_staff_rows()`、`_staff_summary()`（总量、科室数、医生、护士四项一次 SQL 统计）。
3. `_staff_page_result()` 组装分页结构后由 `ok()` 包装返回。

---

## 2. GET /api/staff/doctors —— 医生名录

```mermaid
flowchart TD
    A["GET /api/staff/doctors<br/>list_doctors()<br/>医生名录接口入口"] --> B["repository.list_doctors()<br/>转发到 staff.py 的 list_doctors()"]
    B --> C["conn.execute()<br/>SELECT ... WHERE type='医生'<br/>ORDER BY id"]
    A --> D["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.list_doctors()` 查询 type='医生' 的医护名录，供病历、医嘱等模块下拉选择，由 `ok()` 包装返回。

---

## 3. POST /api/staff —— 新增医护

```mermaid
flowchart TD
    A["POST /api/staff<br/>create_staff()<br/>新增医护接口入口"] --> B["repository.create_staff()<br/>转发到 staff.py 的 create_staff()"]
    B --> C["engine.begin() 事务<br/>hr._insert('staff')<br/>补齐 patients_seen=0 等默认值"]
    C --> D["_columns() / _checked_values()<br/>校验字段与长度后<br/>INSERT 并回读记录"]
    A --> E["ok()<br/>统一成功响应包装<br/>提示「医护人员已创建」"]
```

**代码运行过程：**

1. 请求体解析为 `StaffCreate`，`model_dump()` 转字典（参数转换，图中不画）。
2. `create_staff()` 在事务内调用 `hr._insert()`，自动补齐 `patients_seen=0`、`extra` 等默认值，插入并回读新记录。
3. 由 `ok()` 包装，提示「医护人员已创建」。

---

## 4. GET /api/staff/{staff_id} —— 医护详情

```mermaid
flowchart TD
    A["GET /api/staff/{staff_id}<br/>get_staff()<br/>医护详情接口入口"] --> B["repository.get_staff()<br/>转发到 staff.py 的 get_staff()"]
    B --> C["conn.execute()<br/>SELECT * FROM staff WHERE id"]
    C --> D{"查到记录？"}
    D -- 否 --> E["raise HTTPException(404)<br/>医护人员不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.get_staff()` 按编号参数化查询，查不到抛 404，否则由 `ok()` 包装返回。

---

## 5. PUT /api/staff/{staff_id} —— 更新医护

```mermaid
flowchart TD
    A["PUT /api/staff/{staff_id}<br/>update_staff()<br/>医护更新接口入口"] --> B["repository.update_staff()<br/>转发到 staff.py 的 update_staff()<br/>补充 id 后开启事务"]
    B --> C["hr._update('staff')<br/>_checked_values() 校验<br/>UPDATE 并回读记录"]
    C --> D{"查到记录？"}
    D -- 否 --> E["raise HTTPException(404)<br/>医护人员不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装<br/>提示「医护人员信息已更新」"]
```

**代码运行过程：**

1. 请求体解析为 `StaffUpdate`，`model_dump(exclude_unset=True)` 只取实际提交的字段（参数转换，图中不画）。
2. `update_staff()` 把 id 并入数据后事务内调用 `hr._update()` 更新并回读。
3. 查不到抛 404；成功由 `ok()` 包装返回。

---

## 6. DELETE /api/staff/{staff_id} —— 删除医护

```mermaid
flowchart TD
    A["DELETE /api/staff/{staff_id}<br/>delete_staff()<br/>医护删除接口入口"] --> B["repository.delete_staff()<br/>转发到 staff.py 的 delete_staff()"]
    B --> C["get_staff()<br/>先按编号读取医护资料"]
    C --> D{"查到记录？"}
    D -- 否 --> E["raise HTTPException(404)<br/>医护人员不存在"]
    D -- 是 --> F["标量子查询统计关联记录<br/>medical_records + orders<br/>WHERE doctor = 姓名"]
    F --> G{"有关联记录？"}
    G -- 是 --> H["raise ValueError<br/>→ HTTPException(404)<br/>已关联诊疗记录，不能删除"]
    G -- 否 --> I["DELETE FROM staff<br/>事务内删除记录"]
    I --> J["ok()<br/>统一成功响应包装<br/>提示「医护人员已删除」"]
```

**代码运行过程：**

1. `delete_staff()` 先 `get_staff()` 读取医护资料，不存在直接返回 False → 404。
2. 用一条标量子查询统计该医生名下的病历与医嘱数量，有任一关联即抛 `ValueError`（该医护人员已关联诊疗记录，不能删除），路由层捕获后同样返回 404。
3. 无关联时事务内 DELETE，成功由 `ok()` 包装并提示「医护人员已删除」。
