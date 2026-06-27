import time
import random
import uuid
import asyncio
from typing import Dict, Any
from pathlib import Path
from urllib.parse import urlparse

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.api import logger
import astrbot.api.message_components as Comp


@register(
    "gpt_sovits_tts_local",
    "Amnemon",
    "支持本地 GPT-SoVITS 的文字转语音插件（兼容原版 API + 中日翻译）",
    "1.8.0"
)
class GPTSoVITSTTSLocal(Star):
    def __init__(self, context: Context, config: dict):
        super().__init__(context)
        
        model_prefix = config.get('model_prefix', '【GSVI】')
        if model_prefix == '无前缀':
            model_prefix = ''
        raw_gpt = config.get('gpt_model_name', '')
        raw_sovits = config.get('sovits_model_name', '')
        self.gpt_model_name = f"{model_prefix}{raw_gpt}" if raw_gpt else ''
        self.sovits_model_name = f"{model_prefix}{raw_sovits}" if raw_sovits else ''
        self.character_name = config.get('character_name', '').strip()
        self.version = config.get('version', 'v4')
        self.ref_audio_path = config.get('ref_audio_path', '')
        self.prompt_text = config.get('prompt_text', '')
        self.prompt_text_lang = config.get('prompt_text_lang', '中文')
        self.text_lang = config.get('text_lang', '中英混合')
        
        self.prob = float(config.get('prob', 100.0)) / 100.0
        self.text_limit = int(config.get('text_limit', 0))
        self.cooldown = int(config.get('cooldown', 0))
        self.send_text_with_audio = bool(config.get('send_text_with_audio', False))
        
        self.top_k = int(config.get('top_k', 10))
        self.top_p = float(config.get('top_p', 1.0))
        self.temperature = float(config.get('temperature', 1.0))
        self.speed_facter = float(config.get('speed_facter', 1.0))
        self.split_sentence = bool(config.get('split_sentence', True))

        self.api_host = config.get('api_host', 'localhost')
        self.api_port = int(config.get('api_port', 8000))
        self.outputs_path = config.get('outputs_path', '').strip()
        self.tts_timeout = int(config.get('tts_timeout', 5)) * 60  # 转换为秒

        # ====== 翻译功能配置 ======
        self.translate_enabled = bool(config.get('translate_enabled', False))
        self.translate_api_url = config.get('translate_api_url', '').strip().rstrip('/')
        self.translate_api_key = config.get('translate_api_key', '')
        self.translate_model = config.get('translate_model', 'gpt-4o-mini')
        self.translate_timeout = int(config.get('translate_timeout', 30))

        self.base_url = f"http://{self.api_host}:{self.api_port}"
        self.temp_dir = Path(__file__).parent / "temp_audio"
        self.temp_dir.mkdir(exist_ok=True)

        self._session_state: Dict[str, Any] = {}
        
        logger.info(f"[GPTSoVITSTTSLocal] 插件已加载，TTS 服务地址: {self.base_url}")
        char_tag = f" | 角色: {self.character_name}" if self.character_name else ""
        logger.info(f"[GPTSoVITSTTSLocal] GPT模型: {self.gpt_model_name}, SoVITS模型: {self.sovits_model_name}{char_tag}")
        if self.translate_enabled:
            logger.info(f"[GPTSoVITSTTSLocal] 翻译已启用: {self.translate_api_url} (model={self.translate_model})")

    async def _translate(self, text: str) -> str:
        """调用 OpenAI 兼容 API 将中文翻译为日文"""
        import httpx
        try:
            payload = {
                "model": self.translate_model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "你是一个专业的日中转译助手。"
                            "将输入的日语翻译为自然流畅的中文。"
                            "只返回中文译文，不要有任何解释、标记或额外文字。"
                            "保留原文的语气和情感。"
                            "翻译成符合中文习惯的自然表达。"
                        )
                    },
                    {"role": "user", "content": text}
                ],
                "temperature": 0.3,
                "max_tokens": 2048,
            }
            headers = {"Content-Type": "application/json"}
            if self.translate_api_key:
                headers["Authorization"] = f"Bearer {self.translate_api_key}"

            async with httpx.AsyncClient(timeout=self.translate_timeout) as client:
                resp = await client.post(
                    f"{self.translate_api_url}/chat/completions",
                    json=payload,
                    headers=headers
                )
                resp.raise_for_status()
                data = resp.json()
                translated = data["choices"][0]["message"]["content"].strip()
                logger.info(f"[GPTSoVITSTTSLocal] 翻译完成: {text[:30]}... → {translated[:30]}...")
                return translated
        except Exception as e:
            error_body = ""
            try:
                error_body = resp.text[:800]
            except:
                pass
            logger.error(f"[GPTSoVITSTTSLocal] 翻译失败: {e} | text={text[:50]}... | body={error_body}，使用原文")
            return text  # 降级：返回原文

    async def _post(self, endpoint: str, data: dict, return_json=True):
        import httpx
        try:
            logger.debug(f"[GPTSoVITSTTSLocal] 正在请求 {self.base_url}{endpoint}，参数: {data}")
            async with httpx.AsyncClient(timeout=self.tts_timeout) as client:
                resp = await client.post(f"{self.base_url}{endpoint}", json=data)
                
                if not return_json:
                    return resp.content
                
                try:
                    json_data = resp.json()
                    logger.debug(f"[GPTSoVITSTTSLocal] 收到 JSON 响应: {json_data}")
                    return json_data
                except Exception:
                   return resp.content

        except Exception as e:
            logger.error(f"[GPTSoVITSTTSLocal] 请求失败 {endpoint}: {e}")
            raise

    async def _download_audio(self, url: str) -> bytes:
        import httpx
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                return resp.content
        except Exception as e:
            logger.error(f"[GPTSoVITSTTSLocal] 下载音频失败 {url}: {e}")
            return None

    @filter.on_decorating_result()
    async def on_decorating_result(self, event: AstrMessageEvent):
        """
        LLM 回复后触发，进行 TTS 转换
        """
        result = event.get_result()
        if not result or not result.chain:
            return

        # 提取纯文本部分并记录索引
        full_text = ""
        plain_indices = []
        for i, comp in enumerate(result.chain):
            if isinstance(comp, Comp.Plain):
                full_text += comp.text
                plain_indices.append(i)
        
        full_text = full_text.strip()
        if not full_text:
            return

        # 概率触发
        if random.random() > self.prob:
            return

        # 检查冷却
        session_id = event.session_id
        now = time.time()
        last_time = self._session_state.get(session_id, {}).get("last_trigger", 0)
        if self.cooldown > 0 and now - last_time < self.cooldown:
            return
        
        # 记录触发时间
        if session_id not in self._session_state:
            self._session_state[session_id] = {}
        self._session_state[session_id]["last_trigger"] = now

        # 文本截断
        tts_text = full_text
        if self.text_limit > 0 and len(tts_text) > self.text_limit:
            logger.warning(f"[GPTSoVITSTTSLocal] 文本过长，截断前 {self.text_limit} 个字符")
            tts_text = tts_text[:self.text_limit]

        logger.info(f"[GPTSoVITSTTSLocal] 开始转换语音: {tts_text[:20]}...")

        # 构造请求参数（日文直接送 TTS，无需翻译）
        payload = {
            "text": tts_text,
            "text_language": "ja",
        }

        try:
            # 调用原版 API 根路径，直接返回音频二进制
            import httpx
            audio_data = None
            async with httpx.AsyncClient(timeout=self.tts_timeout) as client:
                resp = await client.post(f"{self.base_url}/", json=payload)
                if resp.status_code == 200:
                    audio_data = resp.content
                else:
                    logger.error(f"[GPTSoVITSTTSLocal] TTS API returned status {resp.status_code}: {resp.text[:200]}")
                    return

            if not audio_data or len(audio_data) < 2000:
                logger.error(f"[GPTSoVITSTTSLocal] TTS returned empty/invalid audio ({len(audio_data)} bytes)")
                return

            # 保存为临时文件
            file_name = f"{uuid.uuid4()}.wav"
            file_path = self.temp_dir / file_name
            with open(file_path, "wb") as f:
                f.write(audio_data)
            
            logger.info(f"[GPTSoVITSTTSLocal] 音频已保存: {file_path} ({len(audio_data)} bytes)")

            # 服务端 outputs 路径（非 GSVI 模式不需要清理服务端文件）
            server_wav_path = None

            # ====== 日→中翻译（用于文字显示）======
            display_text = full_text  # 默认显示原文
            if self.translate_enabled:
                try:
                    display_text = await self._translate(full_text)
                except Exception:
                    display_text = full_text  # 翻译失败则降级显示原文

            # 修改消息链
            record_comp = Comp.Record(file=str(file_path))
            try:
                if getattr(record_comp, 'text', None) is None:
                    record_comp.text = ""
            except Exception:
                pass

            if plain_indices:
                for i in sorted(plain_indices, reverse=True):
                    del result.chain[i]

                insert_pos = min(plain_indices[0], len(result.chain))

                if self.send_text_with_audio or self.translate_enabled:
                    # 显示翻译后的中文（翻译启用）或原文（send_text_with_audio）
                    result.chain.insert(insert_pos, Comp.Plain(f"\n{display_text}"))
                    result.chain.insert(insert_pos + 1, record_comp)
                else:
                    result.chain.insert(insert_pos, record_comp)
            else:
                 result.chain.append(record_comp)
            
            # 清理本地临时文件（60 秒后）
            asyncio.create_task(self._cleanup_later(file_path, delay=60))

            if server_wav_path:
                asyncio.create_task(self._cleanup_later(server_wav_path, delay=5))

        except Exception as e:
            logger.error(f"[GPTSoVITSTTSLocal] TTS 转换异常: {e}")

    async def _cleanup_later(self, path: Path, delay=60):
        await asyncio.sleep(delay)
        try:
            if path.exists():
                path.unlink()
                logger.debug(f"[GPTSoVITSTTSLocal] 清理临时文件: {path}")
        except Exception as e:
            logger.warning(f"[GPTSoVITSTTSLocal] 清理文件失败: {e}")
