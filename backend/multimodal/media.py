from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
import textwrap
import wave
import fitz
from PIL import Image, ImageDraw, ImageFont, ImageOps
import imageio_ffmpeg
from backend.multimodal import config

# 各用途允许上传的扩展名白名单。
UPLOAD_WHITELIST = {'report': {'.png', '.jpg', '.jpeg', '.webp', '.pdf'},
                    'knowledge': {'.png', '.jpg', '.jpeg', '.webp', '.pdf', '.txt', '.md'},
                    'audio': {'.mp3', '.wav', '.ogg', '.webm', '.m4a'}, 'video': {'.mp4', '.webm'}}
# 扩展名到 MIME 类型的推导表。
MIME_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
              '.pdf': 'application/pdf', '.txt': 'text/plain', '.md': 'text/plain', '.mp3': 'audio/mpeg',
              '.wav': 'audio/wav', '.ogg': 'audio/ogg', '.webm': 'video/webm', '.m4a': 'audio/mp4', '.mp4': 'video/mp4'}


def ffmpeg(args):
    """以参数列表运行 FFmpeg，禁止交互并设置处理时限。"""
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-y', '-v', 'error', *args],
                            capture_output=True, timeout=180)
    if result.returncode:
        raise ValueError('音视频无法解码或合成，请检查文件是否完整及格式是否支持')

def png(data):
    """检查真实图片编码、旋转方向和像素规模，统一输出 PNG。"""
    try:
        with Image.open(BytesIO(data)) as original:
            if original.width * original.height > 25_000_000:
                raise ValueError('图片像素过大，请缩小到 2500 万像素以内')
            image = ImageOps.exif_transpose(original)
            if image.mode != 'RGB':
                # 非 RGB 模式必须先统一色彩再缩放，才能与原实现逐像素一致。
                image = image.convert('RGB')
            # RGB 原图无需转换，直接在原位缩放，省去一次全尺寸 RGB 位图复制。
            image.thumbnail((2200, 2200))
            output = BytesIO()
            image.save(output, format='PNG')
            return output.getvalue()
    except ValueError:
        raise
    except Exception:
        raise ValueError('图片无法读取，请检查文件是否完整') from None

def pages(path):
    """读取图像或 PDF，每页返回预览 PNG 和可直接提取的文字。"""
    if path.suffix.lower() != '.pdf':
        return [(png(path.read_bytes()), '')]
    result = []
    with fitz.open(path) as document:
        if document.is_encrypted or not 1 <= len(document) <= config.MAX_PAGES:
            raise ValueError('请上传未加密且不超过 12 页的 PDF')
        for page in document:
            # 根据页面尺寸控制渲染像素，避免异常 PDF 创建巨大位图。
            scale = min(1.8, 2200 / max(page.rect.width, page.rect.height, 1))
            result.append((page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes('png'),
                           page.get_text().strip()))
    return result

def validate_image(data):
    """校验图片真实内容：解码、旋转与像素规模检查后输出 PNG。"""
    png(data)

def validate_pdf(data):
    """校验 PDF：必须能打开且为未加密的 1～12 页资料。"""
    try:
        document = fitz.open(stream=data, filetype='pdf')
    except Exception:
        raise ValueError('PDF 无法读取，请检查文件是否完整') from None
    with document:
        if document.is_encrypted or not 1 <= len(document) <= config.MAX_PAGES:
            raise ValueError('PDF 须为未加密的 1～12 页资料')

def validate_text(data):
    """校验文本：UTF-8 编码、非空且不超过十万字符。"""
    try:
        text = data.decode('utf-8-sig')
    except UnicodeError:
        raise ValueError('请将文本保存为 UTF-8 编码再上传') from None
    if not text.strip() or len(text) > 100000:
        raise ValueError('请上传非空、十万字符以内的 UTF-8 文本')

def validate_av(data, suffix, purpose):
    """校验音视频可用临时文件试解码。"""
    # 真实解码而非只相信扩展名；后续转写还会校验总时长。
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / ('input' + suffix)
        source.write_bytes(data)
        ffmpeg(['-i', str(source), '-t', '1', '-map', '0:a:0' if purpose == 'audio' else '0:v:0', '-f', 'null', '-'])

def accept(store, owner, filename, data, purpose):
    """校验上传格式和真实内容，再以随机路径保存原件。"""
    suffix = Path(filename or '').suffix.lower()
    if purpose not in UPLOAD_WHITELIST or suffix not in UPLOAD_WHITELIST[purpose] or not data or len(data) > config.MAX_BYTES:
        raise ValueError('文件格式不支持、为空或超过 20 MB')
    mime = MIME_TYPES[suffix]
    if mime.startswith('image/'):
        validate_image(data)
    elif suffix == '.pdf':
        validate_pdf(data)
    elif suffix in {'.txt', '.md'}:
        validate_text(data)
    else:
        validate_av(data, suffix, purpose)
    return store.add_file(owner, filename, data, mime, purpose)

def font(size):
    """读取可显示中文的字体，环境缺失时给出可配置提示。"""
    path = Path(config.FONT)
    if not path.is_file():
        raise ValueError('请配置 MM_FONT，指向可显示中文的字体文件')
    return ImageFont.truetype(str(path), size)

def audio_wav(path):
    """浏览器 WebM 或上传音频转为单声道 WAV；超长录音明确拒绝。"""
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / 'audio.wav'
        ffmpeg(['-i', str(path), '-t', '301', '-vn', '-ac', '1', '-ar', '16000', str(target)])
        with wave.open(str(target), 'rb') as recording:
            seconds = recording.getnframes() / recording.getframerate()
        if seconds < 1 or seconds > 300:
            raise ValueError('录音须为 1～300 秒，请拆分较长录音')
        return target.read_bytes()

def wrap_lines(text, typeface, width):
    """按实际字宽折行，避免中文长句将序号独自挤到上一行。"""
    lines = []
    for paragraph in text.splitlines():
        current = ''
        for character in paragraph:
            if current and typeface.getlength(current + character) > width:
                lines.append(current)
                current = character
            else:
                current += character
        if current:
            lines.append(current)
    return lines

def poster(plan, background=None):
    """文生图仅作为插图，所有宣教文字由模板绘制，确保文字可校对。"""
    image = Image.new('RGB', (1200, 1600), '#f4f8f7')
    if background:
        artwork = Image.open(BytesIO(background)).convert('RGB')
        image.paste(ImageOps.fit(artwork, (1200, 420)), (0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((60, 440, 1140, 1530), 30, fill='white')
    draw.text((100, 470), '仁心医院 · 健康宣教', font=font(25), fill='#16756a')
    y = 530
    for line in wrap_lines(plan['title'], font(44), 1000):
        draw.text((100, y), line, font=font(44), fill='#183b38'); y += 58
    for number, point in enumerate(plan['points'], 1):
        y += 22
        draw.text((100, y), f'{number}.', font=font(29), fill='#16756a')
        for line in wrap_lines(point, font(29), 960):
            draw.text((145, y), line, font=font(29), fill='#334d4a'); y += 42
    if y > 1460:
        raise ValueError('海报文字过多，请减少要点长度后重新生成')
    draw.text((100, 1480), '辅助参考 · 个体诊疗请遵医嘱', font=font(22), fill='#647875')
    output = BytesIO(); image.save(output, 'PNG')
    return output.getvalue()

def compose_video(plan, audio, source=None, image=None):
    """以完整旁白长度合成视频；短画面循环，字幕使用中文卡片叠加。"""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        sound = root / 'voice.mp3'; sound.write_bytes(audio)
        title = root / 'card.png'; title.write_bytes(poster(plan, image))
        output = root / 'final.mp4'
        if source:
            clip = root / 'source.mp4'; clip.write_bytes(source)
            # 右侧始终显示已经确认的字幕要点，左侧展示动态或上传画面。
            inputs = ['-stream_loop', '-1', '-i', str(clip), '-loop', '1', '-i', str(title), '-i', str(sound)]
            filters = '[0:v]scale=840:720:force_original_aspect_ratio=decrease,pad=840:720:(ow-iw)/2:(oh-ih)/2,setsar=1[a];[1:v]scale=540:720,setsar=1[b];[a][b]hstack[v]'
            maps = ['-filter_complex', filters, '-map', '[v]', '-map', '2:a:0']
        else:
            inputs = ['-loop', '1', '-i', str(title), '-i', str(sound)]
            maps = ['-vf', 'scale=720:960', '-map', '0:v:0', '-map', '1:a:0']
        ffmpeg([*inputs, *maps, '-c:v', 'libx264', '-preset', 'ultrafast', '-r', '20', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-shortest', '-movflags', '+faststart', str(output)])
        return output.read_bytes()