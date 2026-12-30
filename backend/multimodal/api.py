import json
from fastapi import APIRouter, Request, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from backend.multimodal import config
from backend.multimodal import media
from backend.multimodal.models import AssetInput, ReportCorrection, ChatInput, SpeechInput, KnowledgeEdit, PlanInput, \
    PlanEdit, RenderInput
from backend.multimodal.providers import ProviderError

router = APIRouter(prefix='/api/mm', tags=['多模态医疗辅助'])

def context(request):
    """身份只取服务器核验后的账号，不接受客户端 owner 参数。"""
    return request.app.state.multimodal, str(request.state.user['user_id'])

def public(value):
    """移除内部媒体路径和大向量，保留页面需要的业务字段。"""
    if isinstance(value, list):
        return [public(item) for item in value]
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items() if key not in {'vectors', 'file'}}
    return value

def ok(value):
    """与现有前端 api 工具保持同样的响应封装。"""
    return {'success': True, 'data': public(value)}

@router.get('/info')
def info(request: Request):
    """配置完整只代表可发起调用，不宣称模型已验证可用。"""
    service, _ = context(request)
    return ok(service.providers.info())

@router.post('/assets')
async def upload(request: Request, file: UploadFile = File(...), purpose: str = Form(...)):
    """先限制字节数量，再交给媒体层验证真实文件内容。"""
    service, owner = context(request)
    try:
        data = await file.read(config.MAX_BYTES + 1)
        return ok(await run_in_threadpool(media.accept, service.store, owner, file.filename or '', data, purpose))
    finally:
        await file.close()

@router.get('/assets/{asset_id}')
def asset(request: Request, asset_id: str, download: bool = False):
    """原图与音视频同样核验所属账号；支持浏览器媒体范围请求。"""
    service, owner = context(request)
    path, item = service.store.file(owner, asset_id)
    return FileResponse(path, media_type=item['mime'], filename=item['name'],
                        content_disposition_type='attachment' if download else 'inline',
                        headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})

@router.get('/reports')
def reports(request: Request):
    """恢复本账号上传过的报告。"""
    service, owner = context(request)
    return ok(service.store.list(owner, 'report'))

@router.post('/reports')
def read_report(request: Request, payload: AssetInput):
    """识别只生成待核对结果，不改动医院病历。"""
    service, owner = context(request)
    return ok(service.reports.read(owner, payload.asset_id))

@router.put('/reports/{report_id}/confirm')
def confirm_report(request: Request, report_id: str, payload: ReportCorrection):
    """提交用户核对的表格和正文。"""
    service, owner = context(request)
    return ok(service.reports.confirm(owner, report_id, payload.reading))

@router.get('/sessions')
def sessions(request: Request):
    """列出本账号会话，页面按能力和患者筛选。"""
    service, owner = context(request)
    return ok(service.store.list(owner, 'session'))

@router.post('/chat/stream')
def chat(request: Request, payload: ChatInput):
    """SSE 推送实际进度和最终答复，异常也作为可读事件返回。"""
    service, owner = context(request)

    def events():
        """同步生成器由 Starlette 在线程池驱动，不阻塞事件循环。"""
        try:
            for event in service.chat.stream(owner, payload):
                yield 'data: ' + json.dumps(event, ensure_ascii=False, allow_nan=False) + '\n\n'
        except (ValueError, ProviderError) as exc:
            yield 'data: ' + json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False) + '\n\n'
        except KeyError:
            yield 'data: ' + json.dumps({'type': 'error', 'message': '资料或对话不存在'}, ensure_ascii=False) + '\n\n'
        except Exception:
            yield 'data: ' + json.dumps({'type': 'error', 'message': '咨询暂未完成，请检查模型服务后重试'}, ensure_ascii=False) + '\n\n'

    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

@router.post('/speech/transcribe')
def transcribe(request: Request, payload: AssetInput):
    """音频解码并转写；转写内容仍需页面人工确认。"""
    service, owner = context(request)
    return ok(service.speech.transcribe(owner, payload.asset_id))

@router.post('/speech/speak')
def speak(request: Request, payload: SpeechInput):
    """将选定文字转成可播放的音频。"""
    service, owner = context(request)
    return ok(service.speech.speak(owner, payload.text, payload.speed))

@router.get('/knowledge')
def documents(request: Request):
    """返回文件名、状态与分段数量。"""
    service, owner = context(request)
    return ok(service.knowledge.listing(owner))

@router.post('/knowledge')
def extract_document(request: Request, payload: AssetInput):
    """读取图文资料，先保留待核对正文。"""
    service, owner = context(request)
    return ok(service.knowledge.extract(owner, payload.asset_id))

@router.get('/knowledge/{document_id}')
def document(request: Request, document_id: str):
    """详情展示原页、核对文本和实际切分片段。"""
    service, owner = context(request)
    return ok(service.store.get(owner, document_id, 'document'))

@router.put('/knowledge/{document_id}/index')
def index_document(request: Request, document_id: str, payload: KnowledgeEdit):
    """向量化只有全部成功后才进入可检索状态。"""
    service, owner = context(request)
    return ok(service.knowledge.index(owner, document_id, payload.pages))

@router.get('/education/plans')
def plans(request: Request):
    """恢复以前的脚本与人工确认状态。"""
    service, owner = context(request)
    return ok(service.store.list(owner, 'plan'))

@router.post('/education/plans')
def create_plan(request: Request, payload: PlanInput):
    """检索依据后由语言模型编写宣教草稿。"""
    service, owner = context(request)
    return ok(service.education.plan(owner, payload.topic))

@router.put('/education/plans/{plan_id}/confirm')
def confirm_plan(request: Request, plan_id: str, payload: PlanEdit):
    """生成媒体前明确确认脚本内容。"""
    service, owner = context(request)
    return ok(service.education.confirm(owner, plan_id, payload.plan))

@router.post('/education/plans/{plan_id}/render')
def render_plan(request: Request, plan_id: str, payload: RenderInput):
    """返回持久任务编号；耗时生成在后台执行。"""
    service, owner = context(request)
    return ok(service.education.render(owner, plan_id, payload))

@router.get('/education/jobs')
def jobs(request: Request):
    """页面重开仍能看到任务，不依赖浏览器临时变量。"""
    service, owner = context(request)
    return ok(service.store.list(owner, 'job'))

@router.post('/education/jobs/{job_id}/poll')
def poll_job(request: Request, job_id: str):
    """继续查询已有视频任务，不重复提交。"""
    service, owner = context(request)
    return ok(service.education.poll(owner, job_id))