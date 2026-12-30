import hashlib

from backend.multimodal import config
from backend.multimodal import media

class Speech:
    def __init__(self, store, providers):
        """共享存储与模型连接，不复制业务查询实现。"""
        self.store, self.providers = store, providers
        self._tts_index = {}  # 进程内 {owner: {指纹: 资产编号}} 索引，避免全量扫描。

    def transcribe(self, owner, asset_id):
        """转写结果先展示给用户编辑，不自动当成已确认病史。"""
        path, asset = self.store.file(owner, asset_id)
        if asset['purpose'] != 'audio':
            raise ValueError('请选择录音文件')
        text = self.providers.transcribe(media.audio_wav(path))
        return self.store.save(owner, 'transcript', {'asset_id': asset_id, 'text': text, 'name': asset['name']})

    def audio_key(self, text, speed):
        """相同文字、语速与声音生成的音频内容一致，用指纹复用。"""
        material = '\x00'.join((self.providers.models['tts'], config.VOICE, f'{speed:g}', text))
        return hashlib.sha256(material.encode('utf-8')).hexdigest()

    def _index(self, owner, key, asset_id):
        """登记指纹到资产编号的映射，供下次直接命中。"""
        self._tts_index.setdefault(str(owner), {})[key] = asset_id

    def _find_cached(self, owner, key):
        """按指纹查找已生成过的朗读音频：先查进程内索引，未命中不扫库。"""
        hit = self._tts_index.get(str(owner), {}).get(key)
        if hit:
            try:
                asset = self.store.get(owner, hit, 'asset')
            except KeyError:
                asset = None  # 资产已被外部清理，删除失效索引并回源重新生成。
                self._tts_index.get(str(owner), {}).pop(key, None)
            if asset and asset.get('purpose') == 'generated_audio' and asset.get('key') == key:
                return asset
        return None

    def _synthesize(self, owner, text, speed):
        """调用 TTS 生成音频并落盘，登记指纹索引供下次复用。"""
        audio = self.providers.speech(text, speed)
        asset = self.store.add_file(owner, '回答朗读.mp3', audio, 'audio/mpeg', 'generated_audio', key=self.audio_key(text, speed))
        self._index(owner, asset['key'], asset['id'])
        return asset

    def speak(self, owner, text, speed=1.0):
        """已生成过同样音频时直接复用，避免重复调用 TTS 消耗。"""
        if not text.strip():
            raise ValueError('没有可以朗读的文字')
        cached = self._find_cached(owner, self.audio_key(text, speed))
        if cached:
            return cached
        return self._synthesize(owner, text, speed)
