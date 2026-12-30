# registrations.py 接口调用流程文档

对应文件：`backend/api/routers/registrations.py`，挂号分诊模块（含排队叫号）。

本文件没有统一前缀，各路由写全路径。查询/更新/删除走 `HospitalRepository`，新建挂号和叫号走 `HospitalService`
（两者由 `Depends(...)` 参数注入，图中不画）。仓储实现位于 `backend/repositories/registration.py`；业务层 `ValueError` 转 400/404。

---

## 1. GET /api/registrations —— 挂号分页列表

```mermaid
flowchart TD
    A["GET /api/registrations<br/>list_registrations()<br/>挂号列表接口入口"] --> B["repository.page_registrations()<br/>转发到 registration.py 的 page_registrations()"]
    B --> C["_build_registration_filters()<br/>构建筛选条件与参数"]
    B --> D["_count_registrations()<br/>查过滤后的总条数"]
    B --> E["_page_registration_rows()<br/>按状态+优先级排序<br/>LIMIT/OFFSET 分页"]
    B --> F["_registration_summary()<br/>标量子查询<br/>总量/待叫号/就诊中/已完成"]
    B --> G["_registration_page_result()<br/>组装分页返回结构"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 查询参数解析为 `RegistrationPageQuery`（关键字、科室、状态、页码、每页条数）。
2. `page_registrations()` 构建筛选条件后，在同一连接内查总条数、当前页（按待叫号→就诊中→其他，以及急诊→优先→普通排序）和全局指标摘要。
3. 组装分页结构后由 `ok()` 包装返回。

---

## 2. POST /api/registrations —— 新建挂号

```mermaid
flowchart TD
    A["POST /api/registrations<br/>create_registration()<br/>新建挂号接口入口"] --> B["service.create_registration()<br/>挂号业务流程"]
    B --> C["repository.create_registration()<br/>转发到 registration.py"]
    C --> D{"抛 ValueError？"}
    D -- 业务校验失败 --> E["raise HTTPException(400)<br/>页面就地提示"]
    D -- 成功 --> F["repository.save_audit()<br/>MongoDB 写入审计日志<br/>registration.created"]
    F --> G["ok()<br/>统一成功响应包装<br/>提示「挂号成功」"]
    C --> H["hr.get_patient()<br/>按患者编号读取主档"]
    H --> I{"患者存在？"}
    I -- 否 --> J["raise ValueError<br/>患者不存在"]
    I -- 是 --> K["_next_queue_number()<br/>生成当日科室下一队列号"]
    K --> L["_registration_values()<br/>组装挂号写入值<br/>校验指定医护存在"]
    L --> M["hr._insert('registrations')<br/>事务内插入并回读"]
    M --> N["_sync_patient_on_create()<br/>UPDATE patients<br/>更新科室并置为候诊中"]
```

**代码运行过程：**

1. 请求体解析为 `RegistrationCreate`，转字典（参数转换，图中不画）后调用 `service.create_registration()`。
2. 业务层调用 `repository.create_registration()`（registration.py）：先 `hr.get_patient()` 校验患者存在，否则抛 `ValueError` → 400。
3. 事务内依次：`_next_queue_number()` 生成当日科室内的下一个队列号；`_registration_values()` 组装写入值并校验指定医护存在；`hr._insert()` 插入挂号并回读；`_sync_patient_on_create()` 更新患者科室与状态为「候诊中」。
4. 回到业务层后 `repository.save_audit()` 向 MongoDB 写入审计日志（registration.created）。
5. 成功则由 `ok()` 包装，提示「挂号成功」。

---

## 3. PUT /api/registrations/{reg_id} —— 更新挂号

```mermaid
flowchart TD
    A["PUT /api/registrations/{reg_id}<br/>update_registration()<br/>挂号更新接口入口"] --> B["repository.update_registration()<br/>转发到 registration.py"]
    B --> C["_check_update_rules()<br/>hr.get_registration() 读取当前记录<br/>校验状态可改/目标状态合法/不能转科"]
    C --> D{"记录存在且规则通过？"}
    D -- 否/已结束等 --> E["raise HTTPException(404)<br/>挂号记录不存在"]
    D -- 是 --> F["_build_registration_update()<br/>筛选有效字段并校验长度"]
    F --> G{"有有效修改字段？"}
    G -- 否 --> H["返回当前记录<br/>ok() 包装"]
    G -- 是 --> I["事务内 UPDATE registrations<br/>_sync_patient_on_finish()<br/>结束后联动患者状态<br/>（无其他活动挂号才更新）"]
    I --> J["hr.get_registration()<br/>回读最新记录"]
    J --> K["ok()<br/>统一成功响应包装<br/>提示「挂号记录已更新」"]
```

**代码运行过程：**

1. 请求体解析为 `RegistrationUpdate`，`model_dump(exclude_unset=True)` 只取实际提交的字段（参数转换，图中不画）。
2. `_check_update_rules()` 先读取挂号并校验：记录存在、状态在待叫号/就诊中、目标状态只能为已完成/已取消、不允许转科，违规抛 `ValueError`（部分场景转 404）。
3. `_build_registration_update()` 筛选有效字段并做长度校验；无有效字段直接返回当前记录。
4. 事务内 UPDATE 后 `_sync_patient_on_finish()`：挂号结束且该患者无其他活动挂号时，联动更新患者状态（已完成→已接诊，已取消→待就诊），最后回读记录由 `ok()` 包装。

---

## 4. DELETE /api/registrations/{reg_id} —— 取消挂号

```mermaid
flowchart TD
    A["DELETE /api/registrations/{reg_id}<br/>delete_registration()<br/>取消挂号接口入口"] --> B["repository.delete_registration()<br/>转调 update_registration()<br/>状态设为已取消"]
    B --> C["同上：_check_update_rules()<br/>→ UPDATE → _sync_patient_on_finish()"]
    C --> D{"更新成功？"}
    D -- 否 --> E["raise HTTPException(404)<br/>挂号记录不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装<br/>提示「挂号记录已取消」"]
```

**代码运行过程：**

1. `delete_registration()` 并非物理删除，而是调用 `update_registration()` 把状态置为「已取消」，复用全部校验与患者状态联动逻辑。
2. 更新失败抛 404；成功由 `ok()` 包装，提示「挂号记录已取消」。

---

## 5. POST /api/queue/call —— 排队叫号

```mermaid
flowchart TD
    A["POST /api/queue/call<br/>call_queue()<br/>叫号接口入口"] --> B["service.call_next()<br/>叫号业务流程"]
    B --> C["repository.call_next()<br/>转发到 registration.py 的 call_next()"]
    C --> D["SELECT ... WHERE status='待叫号'<br/>按急诊>优先>普通排序 LIMIT 1"]
    D --> E{"取到待叫号患者？"}
    E -- 否 --> F["raise ValueError<br/>当前没有待叫号患者<br/>→ HTTPException(404)"]
    E -- 是 --> G["事务内 UPDATE<br/>挂号状态→就诊中<br/>患者状态→就诊中"]
    G --> H["hr.get_registration()<br/>回读挂号记录"]
    H --> I["repository.save_audit()<br/>MongoDB 写入审计日志<br/>registration.called"]
    I --> J["ok()<br/>统一成功响应包装<br/>提示「已叫号」"]
```

**代码运行过程：**

1. 按科室（可空 = 全部）调用 `service.call_next()` → `repository.call_next()`。
2. 仓储层按优先级（急诊>优先>普通）+ 日期 + 队列号排序取待叫号第一条；没有则返回 None，业务层抛 `ValueError` 转 404。
3. 取到后在事务内同时更新挂号与患者状态为「就诊中」，回读挂号记录。
4. 业务层再 `repository.save_audit()` 写审计日志（registration.called），由 `ok()` 包装，提示「已叫号」。
