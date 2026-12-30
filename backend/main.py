from backend.multimodal.service import MultimodalService
from backend.services.ai_service import MedicalAIService

if __package__ in (None, ""):
    import sys
    from pathlib import Path

    project_root = Path(__file__).resolve().parent.parent
    # 只在搜索路径缺少项目目录时补入，避免重复添加。
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    __package__ = "backend"

from pathlib import Path
from fastapi import FastAPI, Request,Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse,RedirectResponse,StreamingResponse
from fastapi.staticfiles import StaticFiles
from .core.config import APP_HOST, APP_NAME, APP_PORT, DEBUG, FRONTEND_DIR
from .repositories.hospital import HospitalRepository
from .api.routers import (monitor,patients,staff,auth,system,registrations,
                          records,orders,wards,dashboard, statistics,
                          knowledge_documents,ai)
from .multimodal.api import router as api_router
from .services.auth_service import AuthService,COOKIE_NAME
from urllib.parse import quote
from starlette.concurrency import run_in_threadpool
from .services.hospital_service import HospitalService


# ==================== 鉴权中间件的辅助函数 ====================

# 不需要登录就能访问的登录页与开放接口。
_LOGIN_PAGES = {'/pages/login.html', '/frontend/pages/login.html'}
#不对这两个接口验证登录
_PUBLIC_APIS = {'/api/auth/login', '/api/monitor/health', "/api/auth/logout", "/docs", "/openapi.json"}
# 静态资源前缀，直接放行，不做登录校验。
_STATIC_ASSET_PREFIXES = ('/js/', '/css/', '/frontend/js/', '/frontend/css/')
# 导航脚本的关键字标记，用于避免重复注入。
_NAVIGATION_MARKER = b'mm-navigation.js'
# 页面导航脚本的注入片段，插在 </body> 之前。
_NAVIGATION_SNIPPET = b'<script src="/js/mm-navigation.js"></script></body>'


def _is_public_path(path: str) -> bool:
    """公共路径白名单：登录页与无需登录的开放接口。"""
    return path in _LOGIN_PAGES or path in _PUBLIC_APIS


def _is_static_asset(path: str) -> bool:
    """判断是否为 css/js 静态资源请求。"""
    return path.startswith(_STATIC_ASSET_PREFIXES)


def _check_csrf(request: Request) -> bool:
    """非 GET 请求的 Origin 跨站校验，返回 False 表示应拒绝该请求。"""
    if request.method in {'GET', 'HEAD', 'OPTIONS'}:
        return True
    #从头信息
    origin = request.headers.get('origin')
    if not origin:
        return True
    return origin == str(request.base_url).rstrip('/')


def _csrf_reject_response() -> JSONResponse:
    """跨站提交的 403 拒绝响应。"""
    return JSONResponse(status_code=403,
                        content={'success': False, 'message': '不允许跨站提交，请从本系统页面操作'})


def _unauthenticated_response(request: Request) -> Response:
    """未登录时的双分支响应：API 返回 401 JSON，页面 303 重定向回登录页并携带 next。"""
    path = request.url.path
    if path.startswith('/api/'):
        return JSONResponse(status_code=401,
                            content={'success': False, 'message': '尚未登录或登录已过期，请重新登录'},
                            headers={'Cache-Control': 'no-store'})
    next_path = path + ('?' + request.url.query if request.url.query else '')
    return RedirectResponse('/pages/login.html?next=' + quote(next_path, safe=''), status_code=303,
                            headers={'Cache-Control': 'no-store'})


async def _check_session(request: Request, auth) -> Response | None:
    """根据 Cookie 校验会话；核验失败或未登录时返回错误响应，成功则挂载用户并返回 None。"""
    try:
        user = await run_in_threadpool(auth.user, request.cookies.get(COOKIE_NAME, ''))
    except Exception:
        # 会话查询故障与未登录区分开，避免误判成需要重新登录。
        return JSONResponse(status_code=503,
                            content={'success': False, 'message': '登录状态暂时无法核验，请稍后重试'})
    if not user:
        return _unauthenticated_response(request)
    request.state.user = user
    return None


def _inject_navigation(body: bytes) -> bytes:
    """在 </body> 之前注入页面导航脚本；已包含导航脚本时原样返回。"""
    if _NAVIGATION_MARKER in body:
        return body
    return body.replace(b'</body>', _NAVIGATION_SNIPPET)


def _should_stream(response: Response, request: Request) -> bool:
    """判断是否对 HTML 响应做导航脚本流式注入（与原缓冲注入同一条件）。"""
    return (response.status_code == 200
            and 'text/html' in response.headers.get('content-type', '')
            and 'login.html' not in request.url.path)


async def _forward_with_injection(response: Response) -> Response:
    """逐块流式转发 HTML 响应，仅在文档结尾注入导航脚本，不再整体缓冲。

    只保留流末尾一个固定小窗口（覆盖 '</body>' 与注入片段所在区域），
    其余字节即时转发。'</body>' 跨块边界由窗口保证完整落在末尾内容里。
    导航标记出现在流中任意位置时（含跨块边界）不做注入，与原整体缓冲行为一致。
    """
    # 末尾缓冲窗口：需容纳最后一个 '</body>'（7 字节）与注入片段本身。
    window_size = len(_NAVIGATION_SNIPPET) + 8
    # 跨块边界检测所需的衔接字节数（标记长度减一）。
    carry_size = len(_NAVIGATION_MARKER) - 1

    async def stream_with_injection():
        tail = b''
        seen_marker = False

        async for chunk in response.body_iterator:
            # 标记检测：块自身 + 前块末尾衔接字节；标记结束字节落在本块内必被命中。
            if not seen_marker:
                scanned = (tail[-carry_size:] if tail else b'') + chunk
                seen_marker = _NAVIGATION_MARKER in scanned
            # 窗口之外的部分立即转发，窗口内留待流结束判定注入。
            combined = tail + chunk
            if len(combined) > window_size:
                yield combined[:-window_size]
                tail = combined[-window_size:]
            else:
                tail = combined
        # 流结束：对最后不足一个窗口的内容做整体注入判定。
        yield _inject_navigation(tail)

    # 剥除与 body 长度相关的缓存指纹头，避免 content-length 与注入后的实际长度不一致。
    headers = {k: v for k, v in response.headers.items() if k.lower() not in {'content-length', 'etag'}}
    return StreamingResponse(stream_with_injection(), status_code=response.status_code,
                             headers=headers, background=response.background)


async def _finalize_response(response: Response, request: Request) -> Response:
    """统一添加响应缓存头，并对非登录页的 HTML 响应流式注入导航脚本。"""
    response.headers['Cache-Control'] = 'no-store'
    if _should_stream(response, request):
        return await _forward_with_injection(response)
    return response


# ==================== create_app 的装配辅助函数 ====================

def _build_middleware(app: FastAPI) -> None:
    """注册 CORS 中间件，允许前后端跨域。"""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )


def _mount_static(app: FastAPI) -> None:
    """把静态资源目录映射为页面可访问的 URL。"""
    app.mount("/frontend", StaticFiles(directory=FRONTEND_DIR), name="frontend")

    app.mount("/css", StaticFiles(directory=FRONTEND_DIR / "css"), name="css")

    app.mount("/js", StaticFiles(directory=FRONTEND_DIR / "js"), name="js")

    app.mount("/pages", StaticFiles(directory=FRONTEND_DIR / "pages"), name="pages")


def _register_routes(app: FastAPI) -> None:
    """注册页面入口与健康检查等内置路由。"""
    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(Path(FRONTEND_DIR) / "index.html")

    @app.get("/api/health", include_in_schema=False)
    def api_health():
        # 这里只说明进程能响应，不代表数据库健康。
        return {"success": True, "data": {"service": "up"}}


def _register_error_handlers(app: FastAPI) -> None:
    """注册全局异常处理器。"""
    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        # 异常处理器必须返回 Response，不能像普通路由一样直接返回 dict。
        return JSONResponse(status_code=400, content={
            "success": False, "data": None, "message": str(exc), "error": str(exc)
        })


def _wire_services(app: FastAPI, repository=None, **options) -> None:
    """按依赖顺序装配服务/单例，并挂到 app.state 上共享。"""
    # 创建共享数据访问对象。
    repository_instance = repository or HospitalRepository()
    app.state.repository = repository_instance
    app.state.repo = repository_instance
    app.state.auth = AuthService(repository_instance)
    app.state.hospital_service = HospitalService(repository_instance)
    app.state.medical_aIService = MedicalAIService(repository_instance)
    service = MultimodalService(app.state.repository, app.state.medical_aIService, **options)
    app.state.multimodal = service


def _register_routers(app: FastAPI) -> None:
    """批量注册各业务模块的 HTTP 路由。"""
    routers = [monitor.router,patients.router,staff.router,
               auth.router,system.router,registrations.router,
               records.router,orders.router,wards.router,dashboard.router,
               statistics.router,knowledge_documents.router,ai.router,api_router]
    for router in routers:
        app.include_router(router)
    # 后续章节的路由在此处继续接入。


def _register_auth_middleware(app: FastAPI) -> None:
    """注册登录校验中间件，只负责编排：白名单/静态资源放行 → CSRF → 会话鉴权 → 响应收尾。"""
    @app.middleware('http')
    async def require_login(request: Request, call_next):
        #当用点击功能的时候，判断用户有没有登录，没有登录就跳转到登录页面，回到用户的操作页面
        path = request.url.path
        # 预检请求与静态资源直接放行，不做登录与 CSRF 校验。
        if request.method == 'OPTIONS' or _is_static_asset(path):
            return await call_next(request)
        # 跨站提交的 Origin 校验。
        if not _check_csrf(request):
            return _csrf_reject_response()
        # 公共路径之外统一核验登录状态。
        if not _is_public_path(path):
            denied = await _check_session(request, app.state.auth)
            if denied is not None:
                return denied
        response = await call_next(request)
        return await _finalize_response(response, request)


def create_app(repository=None, ai_service=None,**options) -> FastAPI:
    app = FastAPI(
        title=APP_NAME,
        version="1.0.0",
        description="FastAPI + LangChain 1.x + LangGraph 1.x hospital teaching project",
    )
    _build_middleware(app)
    _mount_static(app)
    _register_routes(app)
    _register_error_handlers(app)
    _wire_services(app, repository, **options)
    _register_routers(app)
    _register_auth_middleware(app)
    return app

app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host=APP_HOST, port=APP_PORT, reload=DEBUG)
