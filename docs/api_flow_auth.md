# auth.py 接口调用流程文档

对应文件：`backend/api/routers/auth.py`，认证模块，路由前缀 `/api/auth`。

会话服务 `AuthService` 挂在 `app.state` 上（登录时直接使用，图中不画注入过程）；
会话校验（读取 Cookie、CSRF 检查、`AuthService.user()` 核验、回写 `request.state.user`）统一在 `backend/main.py` 的中间件里完成，属于所有接口的前置背景，不在各接口图中展开。

---

## 1. POST /api/auth/login —— 登录

```mermaid
flowchart TD
    A["POST /api/auth/login<br/>login(payload, request, response)<br/>登录接口入口"] --> B["_authenticate(payload, repository)<br/>校验账号密码"]
    B --> C["repository.find_user(username, password)<br/>转发到 user.py 的 find_user()"]
    C --> D["engine.connect() 借用连接<br/>SELECT user_id, username, role, name<br/>FROM users WHERE username=<::username><br/>AND password=<::password>"]
    D --> E{"查到用户？"}
    E -- 否 --> F["raise HTTPException(401)<br/>用户名或密码错误"]
    E -- 是 --> G["row_dict() 转字典<br/>user_id 转字符串"]
    G --> H["_issue_session(user, request, response)<br/>签发会话"]
    H --> I["AuthService.revoke(旧 Cookie token)<br/>登录前清掉旧会话<br/>sha256 后从 sessions 删除"]
    I --> J["AuthService.create(user)<br/>创建服务端会话"]
    J --> J1["secrets.token_urlsafe(32)<br/>生成随机令牌"]
    J1 --> J2["Lock 保护的快照式清洗<br/>剔除已过期会话"]
    J2 --> J3["sha256(token) 作为键写入 sessions<br/>冗余用户信息 + 8 小时过期时间"]
    J --> K["response.set_cookie()<br/>写入 HttpOnly 会话 Cookie<br/>samesite=strict, 8 小时"]
    H --> L["_set_auth_cookie(response)<br/>响应头加 Cache-Control: no-store"]
    A --> M["ok({user: user}, 「登录成功」)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 请求体解析为 `LoginRequest`（用户名 + 密码）。
2. `_authenticate()` 调用 `repository.find_user()`，转发到 `user.py` 的 `find_user()`：参数化 SQL 按用户名+密码查询（密码条件只在显式传入时拼接），命中经 `row_dict()` 转字典；查不到抛 401「用户名或密码错误」。
3. `_issue_session()` 先 `AuthService.revoke()` 撤销请求里携带的旧会话 Cookie（登录前清理），再 `AuthService.create()` 创建新会话：生成 32 字节随机 token，在锁内快照剔除过期会话，以 sha256(token) 为键把用户信息和 8 小时过期时间写入内存 sessions 字典，并把 token 写入 `response.set_cookie()` 的 HttpOnly Cookie（samesite=strict，https 下 secure）。
4. `_set_auth_cookie()` 给响应加 `Cache-Control: no-store`，禁止中间层缓存认证响应。
5. 由 `ok({"user": user}, "登录成功")` 包装返回。

---

## 2. GET /api/auth/me —— 当前登录用户

```mermaid
flowchart TD
    A["GET /api/auth/me<br/>me(request)<br/>当前用户接口入口"] --> B["ok(request.state.user)<br/>统一成功响应包装<br/>用户信息由中间件提前写入"]
```

**代码运行过程：**

1. 接口本身没有任何逻辑判断和函数调用：中间件已根据 Cookie 完成 `AuthService.user()` 核验并把用户信息写入 `request.state.user`，这里直接包装返回。

---

## 3. POST /api/auth/logout —— 退出登录

```mermaid
flowchart TD
    A["POST /api/auth/logout<br/>logout(request, response)<br/>退出登录接口入口"] --> B["AuthService.revoke(token)<br/>读取 Cookie 中的会话令牌"]
    B --> C["sha256(token) 后<br/>Lock 内从 sessions 字典删除"]
    A --> D["response.delete_cookie()<br/>移除浏览器的会话 Cookie"]
    A --> E["ok(None, 「已退出登录」)<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `AuthService.revoke()` 把 Cookie 里的 token 做 sha256 后从内存 sessions 字典删除，服务端会话失效。
2. `response.delete_cookie()` 让浏览器移除会话 Cookie。
3. 由 `ok(None, "已退出登录")` 包装返回。
