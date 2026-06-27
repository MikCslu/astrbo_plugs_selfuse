# mikcslu-astrbot-config

My AstrBot custom configuration backup: modified plugins, personality settings, and integration docs.

## Plugins

### astrbot_plugin_voice_library (v2.0.0 — custom)
Voice library plugin in LLM Tool mode. Uses `sing_local_song` and `list_local_songs` tools
for natural language song playback in QQ groups. Includes audio segmentation, WAV→MP3 conversion,
and Mnemosyne memory integration.

### astrbot_plugin_gpt_sovits (v1.8.0 — modified)
GPT-SoVITS TTS plugin modified to work with **original** GPT-SoVITS API (not GSVI).
Includes Chinese→Japanese translation support and frp tunnel configuration.

## Personality

- `personalities/rei_ayanami_personality.txt` — Full Rei Ayanami (绫波丽) system prompt v3.3
  - Language: Japanese only
  - Style: 三無少女 (kuudere), 10-25 chars, flat tone, no emoji
  - Output via TTS with Rei's voice model

## Integration

- `docs/gsv-astrbot-solution.md` — Architecture for GPT-SoVITS × AstrBot integration
  - frp tunnel: GSV server (internal) → Aliyun (public) → AstrBot Docker
  - UFW rules, Docker gateway IP, model paths

## Server Architecture

```
AstrBot (Docker, Aliyun 8.156.65.36)
├── NapCat QQ Bot
├── Voice Library Plugin (local audio)
├── GPT-SoVITS Plugin (frp → GSV server)
├── Mnemosyne (memory)
└── Proactive Chat
```

## Config

- `configs/astrbot_plugin_voice_library_config.json` — Voice library settings
- `configs/astrbot_plugin_gpt_sovits_config.json` — GSV TTS settings (sanitized)
