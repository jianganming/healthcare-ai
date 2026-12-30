from backend.multimodal import media
from backend.multimodal.models import ReportReading


class Reports:
    def __init__(self, store, providers):
        self.store = store
        self.providers = providers

    #获取文件路径和数据结果
    def _load_report_asset(self, owner, asset_id):
        """读取资产并校验用途，返回文件路径与资产信息。"""
        path, asset = self.store.file(owner, asset_id)
        if asset['purpose'] != 'report':
            raise ValueError('请选择报告图片或 PDF')
        return path, asset

    #获取pdf内容
    def _validated_pages(self, path):
        """逐页读取并校验页数上限。"""
        pages = media.pages(path)
        if len(pages) > 12:
            raise ValueError('一次报告识别最多 12 页，请拆分后上传')
        return pages

    #拿到pdf或者图片内容后调用识别大模型
    def _recognize(self, pages):
        """调用视觉模型识别整份报告内容。"""
        return self.providers.structured(ReportReading,
                                         '逐项抄录报告，不诊断。保持原单位和参考范围；模糊处标待核对，不猜测数字。',
                                         '读取这份报告，图片按页码排列。', [page[0] for page in pages], vision=True)

    #存文件
    def _save_previews(self, owner, pages):
        """逐页把预览图写入文件存储，返回预览 ID 列表。"""
        return [self.store.add_file(owner, f'报告第{i + 1}页.png', image, 'image/png', 'preview')['id']
                for i, (image, _) in enumerate(pages)]

    #存库
    def _save_report(self, owner, asset_id, asset, reading, previews):
        """组装报告记录并写入存储。"""
        return self.store.save(owner, 'report', {'asset_id': asset_id, 'name': asset['name'],
                                                 'reading': reading.model_dump(),
                                                 'original_reading': reading.model_dump(),
                                                 'previews': previews, 'confirmed': False, 'revision': 1})

    def read(self, owner, asset_id):
        path, asset = self._load_report_asset(owner, asset_id)
        pages = self._validated_pages(path)
        reading = self._recognize(pages)
        previews = self._save_previews(owner, pages)
        return self._save_report(owner, asset_id, asset, reading, previews)

    def confirm(self, owner, report_id, reading):
        """保存人工核对版本并递增版本号，旧对话不能混用新报告内容。"""
        report = self.store.get(owner, report_id, 'report')
        return self.store.update(owner, report_id, reading=reading.model_dump(), confirmed=True,
                                 revision=report['revision'] + 1)