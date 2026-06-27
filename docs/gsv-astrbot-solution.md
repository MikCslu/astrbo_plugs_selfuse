# GPT-SoVITS × AstrBot 内网穿透集成方案

> **目标**：让部署在内网服务器（无公网 IP）的 GPT-SoVITS 为阿里云上的 AstrBot 提供 TTS 服务。

---

## 架构

```
QQ/NapCat → AstrBot (Docker, 阿里云)
                │
                │ POST / {"text":"...", "text_language":"ja"}
                ▼
frps (阿里云宿主机, port 19880)
                │
                │ frp 隧道
                ▼
frpc (内网服务器) → GSV api.py (0.0.0.0:9880)
                        │
                        ▼
                    NVIDIA A10G (绫波丽 v2ProPlus)
```

---

## 问题清单与解决方案

### 问题 1：内网 GSV 服务器无法被 AstrBot 访问

**原因**：GSV 服务器只有内网 IP，frp 穿透后 AstrBot Docker 容器内仍无法连接。

**解决**：
1. frpc 转发 GSV API 端口：`[gsv-api] local_port=9880, remote_port=19880`
2. AstrBot 配置 `api_host: 172.18.0.1`（Docker 网关 IP，而非公网 IP）
3. 阿里云宿主机添加 ufw 规则允许 Docker 网段访问 frp 端口：
   ```bash
   ufw allow from 172.18.0.0/16 to any port 19880 proto tcp
   ```

### 问题 2：AstrBot 插件期望 GSVI 格式，但服务器是原版 GPT-SoVITS

**原因**：`astrbot_plugin_gpt_sovits` 插件针对 GSVI（推理特化包）的 `/infer_classic` 端点开发，原版 api.py 使用 `POST /` + 直接返回音频二进制。

**解决**：修改插件 `main.py` 的 TTS 调用逻辑——

| 改动前（GSVI 格式） | 改动后（原版格式） |
|---|---|
| `POST /infer_classic` | `POST /` |
| JSON 含 20+ 字段 (gpt_model_name, sovits_model_name, version...) | JSON 仅 `{text, text_language}` |
| 返回 JSON `{audio_url: ...}` → 下载音频 | 直接返回音频二进制 |
| 模型/参考音频在请求中指定 | 模型/参考音频在启动参数中指定 |

关键代码变更：
```python
# 改动前
resp = await self._post("/infer_classic", payload)
audio_url = resp.get("audio_url")
audio_data = await self._download_audio(audio_url)

# 改动后
async with httpx.AsyncClient(timeout=self.tts_timeout) as client:
    resp = await client.post(f"{self.base_url}/", json=payload)
    audio_data = resp.content
```

### 问题 3：参考音频在 AstrBot 服务器上，GSV 服务器访问不到

**原因**：插件配置的 `ref_audio_path` 指向阿里云本地路径，但 GSV api.py 需要本地文件。

**解决**：
1. 将参考音频传至 GSV 服务器：`/root/workdir/GPT-SoVITS/refs/ayanami_ref.wav`
2. 改由 api.py 启动参数 `-dr` 指定，不再通过请求传递

### 问题 4：frpc 未配置 GSV 转发、frpc 未运行

**原因**：frpc 之前只配了 Jupyter 转发，且进程已挂。

**解决**：
```ini
# frpc.ini 新增
[gsv-api]
type = tcp
local_ip = 127.0.0.1
local_port = 9880
remote_port = 19880
```

---

## 改动文件清单

| 文件 | 位置 | 改动 |
|------|------|------|
| `main.py` | 阿里云 `/AstrBot/data/plugins/astrbot_plugin_gpt_sovits/` | 修改 TTS 调用：GSVI → 原版 API |
| `astrbot_plugin_gpt_sovits_config.json` | 阿里云 `/AstrBot/data/config/` | `api_host`: `8.156.65.36` → `172.18.0.1`；`api_port`: `9872` → `19880` |
| `frpc.ini` | 内网服务器 `/root/frp_*/` | 新增 `[gsv-api]` 代理 |
| ufw | 阿里云宿主机 | 新增 `allow 172.18.0.0/16 → :19880` |

### 新增文件

| 文件 | 位置 | 用途 |
|------|------|------|
| `ayanami_ref.wav` | 内网服务器 `/root/workdir/GPT-SoVITS/refs/` | 绫波丽参考音频（259KB） |

---

## GSV API 启动命令

```bash
cd /root/workdir/GPT-SoVITS
python api.py \
  -s "SoVITS_weights_v2ProPlus/Ayanami Rei_e8_s288.pth" \
  -g "GPT_weights_v2ProPlus/Ayanami Rei-e15.ckpt" \
  -dr "refs/ayanami_ref.wav" \
  -dt "テレビゲームって寝ないでするほど面白いもの?" \
  -dl "ja" \
  -a 0.0.0.0 -p 9880 -d cuda
```

---

## 开源方案：增强版 AstrBot GPT-SoVITS 插件

将上述改动封装为一个兼容**原版 GPT-SoVITS API** 的 AstrBot 插件。

### 与原插件的区别

| | 原插件 | 增强版 |
|---|---|---|
| 支持 GSVI（推理特化包） | ✅ | ❌（精简） |
| 支持原版 GPT-SoVITS | ❌ | ✅ |
| 请求复杂 | 20+ 字段 | 2 字段 |
| 模型切换 | 请求级 | 启动参数级 |
| 翻译（中→日） | ❌ | 🚧 开发中 |
| frp 部署文档 | ❌ | ✅ |

### 仓库结构建议

```
astrbot-plugin-gpt-sovits-original/
├── main.py              # 修改后的插件
├── metadata.yaml        # 插件元数据
├── _conf_schema.json    # 精简配置项
├── README.md            # 使用文档（本文档）
└── examples/
    ├── frpc.ini.example # frp 配置示例
    ├── api-start.sh     # GSV 启动脚本
    └── docker-compose.yml.example
```
