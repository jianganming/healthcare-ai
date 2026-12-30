from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from starlette.concurrency import run_in_threadpool

from ...services.ai_service import MedicalAIService
from ...services.knowledge_documents import MAX_FILE_BYTES
from ..deps import get_ai_service
from ..response import ok

router = APIRouter(prefix='/api/ai/knowledge', tags=['知识库文档'])

@router.get('/documents')
def documents(ai: MedicalAIService = Depends(get_ai_service)):
    '''展示是切片好的文档数据'''
    #创建KnowledgeDocuments
    store = ai.knowledge.uploaded
    # 用统一成功响应包装业务数据。
    # 读取已上传文档及索引处理状态。
    # 读取上传格式、大小及向量模型配置供页面展示。
    return ok({'items': store.list(), 'settings': store.settings()})

async def _read_upload(file: UploadFile) -> bytes:
    # 读取上传内容并再次核对文件字节数，超过大小上限立即拒绝上传。
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail='文件不能超过 10 MB')
    return data


async def _run_upload(ai: MedicalAIService, file: UploadFile, data: bytes, chunk_size: int, chunk_overlap: int) -> dict:
    # 在线程池运行同步操作，避免阻塞异步请求。
    return await run_in_threadpool(ai.knowledge.uploaded.upload, file.filename, data, chunk_size, chunk_overlap)


def _duplicate_message(result: dict) -> str:
    # 重复文件返回复用提示，避免误以为新增了另一份资料。
    return '文件已存在' if result.get('duplicate') else '文档已保存'


@router.post('/documents', status_code=201)
async def upload_document(file: UploadFile = File(...), chunk_size: int = Form(500),
                          chunk_overlap: int = Form(80), ai: MedicalAIService = Depends(get_ai_service)):
    '''文件上传操作'''
    try:
        data = await _read_upload(file)
        result = await _run_upload(ai, file, data, chunk_size, chunk_overlap)
        # 用统一成功响应包装业务数据。
        return ok(result, _duplicate_message(result))
    finally:
        await file.close()

@router.get('/documents/{document_id}/chunks')
def document_chunks(document_id: str, page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
                    ai: MedicalAIService = Depends(get_ai_service)):
    '''读取文档的某一个片段'''
    try:
        # 用统一成功响应包装业务数据。
        # 按页读取文档分段正文。
        return ok(ai.knowledge.uploaded.chunks(document_id, page, page_size))
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except KeyError:
        raise HTTPException(status_code=404, detail='文档不存在') from None

@router.post('/documents/{document_id}/reindex')
def reindex_document(document_id: str, ai: MedicalAIService = Depends(get_ai_service)):
    try:
        # 用统一成功响应包装业务数据。
        # 读取原文件、生成分段并更新向量索引状态。
        return ok(ai.knowledge.uploaded.process(document_id), '文档处理已结束')
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except KeyError:
        raise HTTPException(status_code=404, detail='文档不存在') from None