from concurrent.futures import ThreadPoolExecutor
from enum import StrEnum

from backend.multimodal.models import EducationPlan
from backend.multimodal import media


class JobStatus(StrEnum):
    QUEUED = 'queued'
    RUNNING = 'running'
    SUBMITTING = 'submitting'
    WAITING = 'waiting'
    CHECKING = 'checking'
    COMPOSING = 'composing'
    COMPLETED = 'completed'
    FAILED = 'failed'
    UNCERTAIN = 'uncertain'


# 远端视频模式下，这些 mode 需要先有输入素材
VIDEO_MODES_WITH_ASSET = {'uploaded', 'image_generated'}


class Education:
    """宣教媒体编排：计划 → 确认 → 认领任务 → 后台渲染/远端轮询 → 落库。"""

    def __init__(self, store, providers, knowledge, speech=None):
        self.store = store
        self.providers = providers
        self.knowledge = knowledge
        self.speech = speech  # 可选：旁白优先复用其 TTS 缓存
        # 4 worker：海报/旁白/合成均为网络或 FFmpeg 等待型，4 并发低于 CPU 饱和点
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix='multimodal')

    # ---------- 计划 ----------

    def plan(self, owner, topic):
        references = self.knowledge.search(owner, topic)
        if not references:
            raise ValueError('请先在图文知识库上传并向量化与主题相关的资料')
        text = '\n'.join(r['content'] for r in references)
        plan = self.providers.structured(
            EducationPlan,
            '只依据资料编写通俗宣教，保留适用范围；不新增诊断或药物剂量。画面只作示意，不绘制文字。',
            '主题：' + topic + '\n依据：\n' + text,
        )
        return self.store.save(owner, 'plan', {
            'plan': plan.model_dump(),
            'references': references,
            'confirmed': False,
            'revision': 1,
        })

    def confirm(self, owner, plan_id, plan):
        old = self.store.get(owner, plan_id, 'plan')
        return self.store.update(
            owner, plan_id,
            plan=plan.model_dump(),
            confirmed=True,
            revision=old['revision'] + 1,
        )

    # ---------- 认领任务 ----------

    def render(self, owner, plan_id, payload):
        """同一版本/媒体类型/输入只认领一次，避免重复付费。"""
        with self.store.lock:                    # 临界区：查重 + 建 job 必须原子
            plan = self._confirmed_plan(owner, plan_id)
            self._validate_asset(owner, payload)
            existing = self._find_existing_job(owner, plan_id, plan, payload)
            if existing is not None:
                return existing
            job = self._create_job(owner, plan_id, plan, payload)
            self.pool.submit(self.work, owner, job['id'])
            return job

    def _confirmed_plan(self, owner, plan_id):
        plan = self.store.get(owner, plan_id, 'plan')
        if not plan['confirmed']:
            raise ValueError('请先核对并确认宣教脚本')
        return plan

    def _validate_asset(self, owner, payload):
        if payload.kind != 'video' or payload.video_mode not in VIDEO_MODES_WITH_ASSET:
            return
        path, asset = self.store.file(owner, payload.asset_id)
        expected = 'video' if payload.video_mode == 'uploaded' else 'report'
        wrong_purpose = asset['purpose'] != expected
        wrong_format = expected == 'report' and path.suffix == '.pdf'
        if wrong_purpose or wrong_format:
            raise ValueError('请选择正确类型的视频或参考图片')

    def _job_key(self, plan_id, plan, payload):
        return [plan_id, plan['revision'], payload.kind, payload.video_mode, payload.asset_id]

    def _find_existing_job(self, owner, plan_id, plan, payload):
        key = self._job_key(plan_id, plan, payload)
        for job in self.store.list(owner, 'job'):
            if job['key'] == key and job['status'] != JobStatus.FAILED:
                return job
        return None

    def _create_job(self, owner, plan_id, plan, payload):
        return self.store.save(owner, 'job', {
            'key': self._job_key(plan_id, plan, payload),
            'plan': plan['plan'],
            'plan_id': plan_id,
            'revision': plan['revision'],
            'render_kind': payload.kind,
            'video_mode': payload.video_mode,
            'input_asset': payload.asset_id,
            'status': JobStatus.QUEUED,
            'message': '等待生成',
            'output_asset': None,
            'request_id': None,
            'audio_asset': None,
        })

    # ---------- 后台执行 ----------

    def work(self, owner, job_id):
        """按 render_kind 分发；任一失败都保留任务记录。"""
        try:
            job = self._set_status(owner, job_id, JobStatus.RUNNING, '正在生成媒体')
            handlers = {
                'poster': self._render_poster,
                'audio': self._render_audio,
                'video': self._render_video,
            }
            return handlers[job['render_kind']](owner, job_id, job)
        except Exception as exc:
            self._fail(owner, job_id, exc)

    # ---------- 静态素材 ----------

    def _render_poster(self, owner, job_id, job):
        background = self.providers.image(job['plan']['visual_prompt'])
        return self.complete(owner, job_id, '宣教海报.png', media.poster(job['plan'], background), 'image/png')

    def _render_audio(self, owner, job_id, job):
        audio = self._narration(owner, job['plan'])
        return self.complete(owner, job_id, '宣教旁白.mp3', audio, 'audio/mpeg')

    # ---------- 旁白 ----------

    def _narration(self, owner, plan):
        """有 Speech 服务时先走 TTS 缓存，否则直接调用 TTS。"""
        if self.speech is None:
            return self.providers.speech(plan['script'])
        asset = self.speech.speak(owner, plan['script'])
        if asset.get('file'):
            return self.store.file(owner, asset['id'])[0].read_bytes()
        return self.providers.speech(plan['script'])

    # ---------- 视频 ----------

    def _render_video(self, owner, job_id, job):
        """远端模式提交任务；本地模式直接合成。"""
        audio = self._narration(owner, job['plan'])
        self._attach_audio(owner, job_id, audio)

        if job['video_mode'] in {'generated', 'image_generated'}:
            return self._submit_remote_video(owner, job_id, job)
        source = self._input_source(owner, job)
        return self.compose(owner, job_id, audio, source)

    def _attach_audio(self, owner, job_id, audio):
        asset = self.store.add_file(owner, '视频旁白.mp3', audio, 'audio/mpeg', 'generated_audio')
        self.store.update(owner, job_id, audio_asset=asset['id'])

    def _input_source(self, owner, job):
        if job['video_mode'] != 'uploaded':
            return None
        return self.store.file(owner, job['input_asset'])[0].read_bytes()

    def _submit_remote_video(self, owner, job_id, job):
        image = None
        if job['video_mode'] == 'image_generated':
            image = media.png(self.store.file(owner, job['input_asset'])[0].read_bytes())
        # 先置 submitting：若中途中断，不允许自动再次提交远端任务
        self._set_status(owner, job_id, JobStatus.SUBMITTING, '正在提交短片生成任务')
        request_id = self.providers.video_submit(job['plan']['visual_prompt'], image)
        return self._set_status(
            owner, job_id, JobStatus.WAITING,
            '短片正在云端生成，稍后刷新即可继续查询',
            request_id=request_id,
        )

    # ---------- 远端轮询 ----------

    def poll(self, owner, job_id):
        """页面刷新：只查已有远端编号，成功后认领一次本地合成。"""
        with self.store.lock:                    # 临界区：checking 状态只置一次
            job = self.store.get(owner, job_id, 'job')
            if job['status'] != JobStatus.WAITING:
                return job
            self._set_status(owner, job_id, JobStatus.CHECKING, '正在查询短片进度')

        try:
            result = self.providers.video_status(job['request_id'])
            return self._handle_remote_status(owner, job_id, result)
        except Exception:
            self._set_status(owner, job_id, JobStatus.WAITING,
                             '本次查询失败，远端编号已保存，可继续查询')
            return self.store.get(owner, job_id, 'job')

    def _handle_remote_status(self, owner, job_id, result):
        status = result.get('status')
        if status == 'Succeed':
            url = result['results']['videos'][0]['url']
            self._set_status(owner, job_id, JobStatus.COMPOSING,
                             '短片已生成，正在合成完整旁白和文字要点')
            self.pool.submit(self.finish_remote, owner, job_id, url)
        elif status in {'Failed', 'Canceled', 'Cancelled'}:
            self._set_status(owner, job_id, JobStatus.FAILED,
                             '提供方未能生成短片，请核对配置后重试')
        else:
            self._set_status(owner, job_id, JobStatus.WAITING,
                             '短片仍在生成，请稍后刷新')
        return self.store.get(owner, job_id, 'job')

    def finish_remote(self, owner, job_id, url):
        """及时下载临时视频，再与完整语音合成。"""
        try:
            job = self.store.get(owner, job_id, 'job')
            audio = self.store.file(owner, job['audio_asset'])[0].read_bytes()
            self.compose(owner, job_id, audio, self.providers.download(url))
        except Exception:
            # request_id 保留：可重新查到媒体后合成，不重新提交生成
            self._set_status(owner, job_id, JobStatus.WAITING,
                             '短片下载或合成暂未成功，可继续查询原任务')

    # ---------- 合成与收尾 ----------

    def compose(self, owner, job_id, audio, source):
        """短片循环覆盖完整旁白；文字为整段可见要点，不冒称逐字字幕。"""
        job = self._set_status(owner, job_id, JobStatus.COMPOSING, '正在合成完整宣教视频')
        data = media.compose_video(job['plan'], audio, source=source)
        return self.complete(owner, job_id, '宣教视频.mp4', data, 'video/mp4')

    def complete(self, owner, job_id, name, data, mime):
        """先保存媒体，成功后才标记完成。"""
        asset = self.store.add_file(owner, name, data, mime, 'generated')
        return self.store.update(
            owner, job_id,
            status=JobStatus.COMPLETED,
            output_asset=asset['id'],
            message='已完成，可预览或下载',
        )

    def _fail(self, owner, job_id, exc):
        current = self.store.get(owner, job_id, 'job')
        uncertain = current['status'] == JobStatus.SUBMITTING and getattr(exc, 'uncertain', True)
        if uncertain:
            message = '远端提交结果未知，请先在提供方控制台核对，系统不会自动重复提交'
            return self._set_status(owner, job_id, JobStatus.UNCERTAIN, message)
        message = '媒体生成失败，脚本已保留；请检查对应模型与额度后重试'
        return self._set_status(owner, job_id, JobStatus.FAILED, message)

    def _set_status(self, owner, job_id, status, message, **extra):
        """统一推进 job 状态，减少满屏 store.update(status=..., message=...)。"""
        return self.store.update(owner, job_id, status=status, message=message, **extra)

    def close(self):
        """正常退出时等待本地生成写入任务状态。"""
        self.pool.shutdown(wait=True)