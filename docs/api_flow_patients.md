# patients.py 接口调用流程文档

对应文件：`backend/api/routers/patients.py`，患者管理模块，路由前缀 `/api/patients`。

`HospitalRepository` 由 `Depends(get_repository)` 参数注入（图中不画）。仓储方法大多转发到
`backend/repositories/patient.py` 中的同名函数；写入类操作最终经 `HospitalRepository._insert()` / `_update()` 完成参数化 SQL 执行与回读。

---

## 1. GET /api/patients —— 患者分页列表

```mermaid
flowchart TD
    A["GET /api/patients<br/>list_patients()<br/>患者列表接口入口"] --> B["repository.page_patients()<br/>转发到 patient.py 的 page_patients()"]
    B --> C["_build_patient_filters()<br/>构建筛选条件与参数"]
    B --> D["_count_patients()<br/>查过滤后的总条数"]
    B --> E["_page_patient_rows()<br/>查当前页患者数据<br/>LIMIT/OFFSET 分页"]
    B --> F["_patient_summary()<br/>标量子查询统计<br/>总量/科室数/候诊/住院"]
    B --> G["_patient_page_result()<br/>组装分页返回结构"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 查询参数解析为 `PatientPageQuery`（关键字、科室、状态、页码、每页条数）。
2. `page_patients()` 先用 `_build_patient_filters()` 构建按关键字/科室/状态筛选的 WHERE 子句与参数。
3. 在同一连接内依次调用 `_count_patients()`（总条数）、`_page_patient_rows()`（当前页数据，按 id 倒序 LIMIT/OFFSET）、`_patient_summary()`（一次 SQL 统计患者总量、科室数、候诊、住院人数）。
4. `_patient_page_result()` 组装 items/total/page/pages/summary，由 `ok()` 包装返回。

---

## 2. GET /api/patients/stats —— 患者科室统计

```mermaid
flowchart TD
    A["GET /api/patients/stats<br/>stats()<br/>患者统计接口入口"] --> B["repository.patient_stats()<br/>转发到 patient.py 的 patient_stats()"]
    B --> C["conn.execute()<br/>按科室 GROUP BY 聚合人数"]
    B --> D["hr._count('patients')<br/>统计患者总数"]
    A --> E["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `patient_stats()` 执行按科室 GROUP BY 的聚合 SQL 得到各科室人数。
2. 再调用 `hr._count('patients')` 统计患者总数，与各科室分布组合后由 `ok()` 包装返回。

---

## 3. POST /api/patients —— 患者建档

```mermaid
flowchart TD
    A["POST /api/patients<br/>create_patient()<br/>患者建档接口入口"] --> B["repository.create_patient()<br/>转发到 patient.py 的 create_patient()"]
    B --> C["补齐默认值<br/>性别/年龄/科室/状态等"]
    C --> D["engine.begin() 事务<br/>hr._insert('patients')"]
    D --> E["_columns()<br/>取表结构缓存<br/>生成 INSERT SQL 并回读记录"]
    A --> F["ok()<br/>统一成功响应包装<br/>提示「患者建档成功」"]
```

**代码运行过程：**

1. 请求体解析为 `PatientCreate`，`model_dump()` 转字典（参数转换，图中不画）。
2. `create_patient()` 用默认值补齐可选字段（性别「未说明」、科室「待分诊」、状态「待就诊」等）。
3. 在事务内调用 `hr._insert()`：经 `_columns()` 读取表结构缓存生成 INSERT SQL，执行后回读新记录，由 `ok()` 包装并附加「患者建档成功」。

---

## 4. GET /api/patients/{patient_id}/profile 与 GET /api/patients/{patient_id} —— 患者详情

```mermaid
flowchart TD
    A["GET /api/patients/{patient_id}(/profile)<br/>get_patient()<br/>患者详情接口入口"] --> B["repository.get_patient()<br/>转发到 patient.py 的 get_patient()"]
    B --> C["conn.execute()<br/>SELECT * FROM patients WHERE id"]
    C --> D{"查到患者？"}
    D -- 否 --> E["raise HTTPException(404)<br/>患者不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.get_patient()` → `patient.py` 的 `get_patient()` 按编号参数化查询。
2. 查不到时抛 404；`GET /api/patients/{patient_id}` 直接复用 `get_patient()`，行为一致。
3. 查到则由 `ok()` 包装返回。

---

## 5. PUT /api/patients/{patient_id} —— 更新患者

```mermaid
flowchart TD
    A["PUT /api/patients/{patient_id}<br/>update_patient()<br/>患者更新接口入口"] --> B["repository.update_patient()<br/>补充 id 后开启事务"]
    B --> C["hr._update('patients')<br/>_checked_values() 校验字段与长度<br/>生成 UPDATE SQL 并回读记录"]
    C --> D{"查到患者？"}
    D -- 否 --> E["raise HTTPException(404)<br/>患者不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装<br/>提示「患者信息已更新」"]
```

**代码运行过程：**

1. 请求体解析为 `PatientUpdate`，`model_dump(exclude_unset=True)` 只取实际提交的字段（参数转换，图中不画）。
2. `repository.update_patient()` 把 id 并入数据后在事务内调用 `hr._update()`，内部 `_checked_values()` 校验字段存在性与长度，生成参数化 UPDATE 并回读。
3. 查不到抛 404；成功则由 `ok()` 包装返回。

---

## 6. DELETE /api/patients/{patient_id} —— 删除患者

```mermaid
flowchart TD
    A["DELETE /api/patients/{patient_id}<br/>delete_patient()<br/>患者删除接口入口"] --> B["repository.delete_patient()<br/>转发到 patient.py 的 delete_patient()"]
    B --> C["engine.begin() 事务<br/>DELETE ... AND department='待分诊'<br/>AND status='待就诊'"]
    C --> D{"删除成功？<br/>rowcount > 0"}
    D -- 否（关联或不存在） --> E["raise HTTPException(404)<br/>此患者不能删除或者不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装<br/>提示「患者已删除」"]
```

**代码运行过程：**

1. 调用 `repository.delete_patient()`：SQL 限定只有「待分诊 + 待就诊」的新患者可直接删除，且删除会成功返回 rowcount>0。
2. 返回 False 表示有关联就诊或不存在，抛 404；成功由 `ok()` 包装并提示「患者已删除」。
