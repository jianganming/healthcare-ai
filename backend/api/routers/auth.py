from fastapi import APIRouter, Depends, HTTPException, Request, Response
from ...models.schemas import LoginRequest
from ...repositories.hospital import HospitalRepository
from ..deps import get_repository
from ..response import ok
from ...services.auth_service import COOKIE_NAME, SESSION_SECONDS

router = APIRouter(prefix="/api/auth", tags=["认证"])


def _authenticate(payload: LoginRequest, repository: HospitalRepository) -> dict:
    # 按账号查询用户，传入密码时同时校验密码。
    user = repository.find_user(payload.username, payload.password)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return user


def _issue_session(user: dict, request: Request, response: Response) -> None:
    auth = request.app.state.auth
    #在登录的时候清楚之前登录信息
    auth.revoke(request.cookies.get(COOKIE_NAME, ''))
    # 创建服务端会话，返回浏览器使用的随机令牌。
    token = auth.create(user)
    # 写入 HttpOnly 会话 Cookie，供后续同源请求携带。
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.url.scheme == 'https', samesite='strict', path='/')


def _set_auth_cookie(response: Response) -> None:
    # 禁止浏览器与中间层缓存认证接口的响应。
    response.headers['Cache-Control'] = 'no-store'


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, repository: HospitalRepository = Depends(get_repository)):
    # 校验账号密码，失败时返回 401。
    user = _authenticate(payload, repository)
    # 撤销旧会话并签发新会话，写入 HttpOnly Cookie。
    _issue_session(user, request, response)
    _set_auth_cookie(response)
    # 用统一成功响应包装业务数据。
    return ok({"user": user}, "登录成功")

@router.get("/me")
def me(request: Request):
    # 用统一成功响应包装业务数据。
    return ok(request.state.user)

@router.post("/logout")
def logout(request: Request, response: Response):
    # 注销当前登录会话。
    request.app.state.auth.revoke(request.cookies.get(COOKIE_NAME, ''))
    # 移除浏览器中的会话 Cookie。
    response.delete_cookie(COOKIE_NAME, path='/', httponly=True, samesite='strict')
    # 用统一成功响应包装业务数据。
    return ok(None, "已退出登录")
