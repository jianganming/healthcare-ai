# system.py 接口调用流程文档

对应文件：`backend/api/routers/system.py`，系统管理模块，路由前缀 `/api/system`。

包含模块目录、账号管理（用户增删改查）和数据契约接口。`HospitalRepository` 由 `Depends(get_repository)` 注入（图中不画），
仓储实现位于 `backend/repositories/user.py`。编辑账号提交新密码时会注销该账号的全部已有会话。

---

## 1. GET /api/system/modules —— 模块目录

```mermaid
flowchart TD
    A["GET /api/system/modules<br/>modules()<br/>模块目录接口入口"] --> B["_module_items()<br/>遍历 _MODULE_ENTRIES 静态配置<br/>转为展示条目列表"]
    A --> C["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `_module_items()` 把文件内的 `_MODULE_ENTRIES` 静态配置（分组、前端路由键、页面、名称、描述）逐条转为字典列表。
2. 不查数据库，由 `ok()` 包装返回，前端据此渲染导航菜单。

---

## 2. GET /api/system/users —— 账号列表

```mermaid
flowchart TD
    A["GET /api/system/users<br/>users()<br/>账号列表接口入口"] --> B["repository.list_users()<br/>转发到 user.py 的 list_users()"]
    B --> C["conn.execute()<br/>SELECT user_id, username, role, name<br/>FROM users ORDER BY user_id"]
    B --> D["row_dict() 转字典<br/>user_id 转字符串"]
    A --> E["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.list_users()` 查询全部账号（显式列清单，排除密码字段），每行转字典并把 user_id 转为字符串。
2. 由 `ok()` 包装返回。

---

## 3. POST /api/system/users —— 新建账号

```mermaid
flowchart TD
    A["POST /api/system/users<br/>create_user()<br/>新建账号接口入口"] --> B["repository.save_user(data)<br/>转发到 user.py 的 save_user()<br/>user_id 为 None → 新建"]
    B --> C["SELECT 全部账号<br/>构造 users 列表"]
    C --> D["_check_user_rules()<br/>新建时校验用户名查重"]
    D --> E{"用户名重复？"}
    E -- 是 --> F["raise ValueError<br/>账号名称已存在"]
    E -- 否 --> G["_insert_user()<br/>hr._insert('users')<br/>事务内插入并回读"]
    G --> H["_trim_user_result()<br/>裁剪字段，user_id 转字符串"]
    A --> I["ok()<br/>统一成功响应包装<br/>提示「账号已创建」"]
```

**代码运行过程：**

1. 请求体解析为 `UserCreate`，`model_dump()` 转字典（参数转换，图中不画）。
2. `save_user()` 在事务内先读取全部账号，`_check_user_rules()` 新建时校验用户名查重，重复抛错。
3. 通过后 `_insert_user()`（内部 `hr._insert()`）插入并回读，`_trim_user_result()` 裁剪输出字段。
4. 由 `ok()` 包装，提示「账号已创建」。

---

## 4. PUT /api/system/users/{user_id} —— 编辑账号

```mermaid
flowchart TD
    A["PUT /api/system/users/{user_id}<br/>edit_user()<br/>编辑账号接口入口"] --> B["repository.save_user(data, user_id)<br/>转发到 user.py 的 save_user()<br/>按编号更新"]
    B --> C["SELECT 全部账号 + _check_user_rules()<br/>校验账号存在、保留管理员规则"]
    C --> D["_update_user()<br/>hr._update('users')<br/>事务内更新并回读"]
    D --> E["_trim_user_result()<br/>裁剪字段"]
    A --> F{"提交了新密码？"}
    F -- 是 --> G["_revoke_user_sessions()<br/>AuthService.revoke_user()<br/>按用户编号删除全部会话"]
    F -- 否 --> H["ok()<br/>统一成功响应包装<br/>提示「账号已更新」"]
    G --> H
```

**代码运行过程：**

1. 请求体解析为 `UserUpdate`，调用 `repository.save_user(data, user_id)`：`_check_user_rules()` 校验账号存在、降级最后一个管理员会被拒绝，然后 `_update_user()` 事务内更新并回读。
2. 若提交了新密码（`payload.password` 非空），`_revoke_user_sessions()` → `AuthService.revoke_user()` 注销该账号所有已登录会话，强制用新密码重新登录（真实判断，图中画菱形）。
3. 最后由 `ok()` 包装，提示「账号已更新」。

---

## 5. DELETE /api/system/users/{user_id} —— 删除账号

```mermaid
flowchart TD
    A["DELETE /api/system/users/{user_id}<br/>delete_user()<br/>删除账号接口入口"] --> B["repository.delete_user()<br/>转发到 user.py 的 delete_user()"]
    B --> C["SELECT user_id, role FROM users<br/>定位目标账号"]
    C --> D{"账号存在？"}
    D -- 否 --> E["raise HTTPException(404)<br/>账号不存在"]
    D -- 是 --> F{"是最后一个管理员？"}
    F -- 是 --> G["raise ValueError<br/>不能删除最后一个管理员账号"]
    F -- 否 --> H["事务内 DELETE FROM users"]
    H --> I["ok()<br/>统一成功响应包装<br/>提示「账号已删除」"]
```

**代码运行过程：**

1. 调用 `repository.delete_user()`：先读取全部账号定位目标，不存在返回 False → 404。
2. 若是最后一个管理员，抛 `ValueError`“不能删除最后一个管理员账号”；否则事务内删除。
3. 成功由 `ok()` 包装并提示「账号已删除」。

---

## 6. GET /api/system/data-contract —— 数据契约

```mermaid
flowchart TD
    A["GET /api/system/data-contract<br/>data_contract()<br/>数据契约接口入口"] --> B["repository.data_contract()<br/>hr._columns('patients')<br/>hr._columns('registrations')"]
    B --> C["读取表结构缓存<br/>提炼患者联系字段<br/>与症状长度上限"]
    A --> D["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.data_contract()`：通过 `_columns()` 读取 patients 与 registrations 的表结构缓存，提炼前端可用联系字段（phone、id_card 是否存在）和症状输入长度上限。
2. 由 `ok()` 包装返回。
