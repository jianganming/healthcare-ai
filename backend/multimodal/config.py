import os
from pathlib import Path
from dotenv import dotenv_values
from backend.core import config as hospital

ROOT = hospital.PROJECT_DIR
EXTRA = dotenv_values(ROOT / '.env.multimodal')

def setting(name, default=''):
    """优先读取进程配置，其次读取独立配置，最后采用默认值。"""
    return os.getenv(name) or EXTRA.get(name) or default

DATA_DIR = Path(setting('MM_DATA_DIR', str(hospital.DATA_DIR / 'multimodal')))
BASE_URL = setting('MM_BASE_URL', os.getenv('SILICON_FLOW_BASE_URL') or hospital.OPENAI_BASE_URL).rstrip('/')
API_KEY = setting('MM_API_KEY', os.getenv('SILICON_FLOW_API_KEY') or hospital.OPENAI_API_KEY)
MODELS = {
    'vision': setting('MM_VISION_MODEL', 'Qwen/Qwen3-VL-8B-Instruct'),
    'chat': setting('MM_CHAT_MODEL', hospital.MODEL_NAME),
    'asr': setting('MM_ASR_MODEL', 'FunAudioLLM/SenseVoiceSmall'),
    'tts': setting('MM_TTS_MODEL', 'FunAudioLLM/CosyVoice2-0.5B'),
    'image': setting('MM_IMAGE_MODEL', 'Kwai-Kolors/Kolors'),
    'video': setting('MM_VIDEO_MODEL', 'Wan-AI/Wan2.2-T2V-A14B'),
    'image_video': setting('MM_IMAGE_VIDEO_MODEL', 'Wan-AI/Wan2.2-I2V-A14B'),
}
VOICE = setting('MM_TTS_VOICE', 'anna')
FONT = setting('MM_FONT', 'C:/Windows/Fonts/msyh.ttc')
MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 12

