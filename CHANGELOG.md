# 更新日志 · Changelog

本项目所有重要变更记录于此。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [2.20.0] - 2026-12-20

### 新增 Added
- `scripts/auto_cast.py`：**直接扔小说，自动多角色朗读**。零额外依赖（Python 标准库 + ffmpeg）：旁白/对话切分（“”「」『』引号 + 说话动词归属）、说话人提取、性别/年龄推断（只看含角色名的旁白句，防特征串扰）、TTS 合成、ffmpeg 合并。
- **每角色独立音色**：性别×年龄音色池轮流分配、全局不重样，两个青年女主也听得出谁是谁（此前每组只有一个音色，同组角色共用）。
- **`characters.json` 跨章持久化**：已定角色永不改派，新角色才分配；连载分批生成音色不漂移。用法：`--characters characters.json`，`--dry-run` 只看分配。
- `SKILL.md` **快速路径**：用户直接发小说文本/文件时立即用 `auto_cast.py` 生成，跳过选音色确认；仅当用户说「先选音色」时走确认流程。
- README 大改版：第一屏演示 GIF、功能表、实现路径 SVG 拆解图（`assets/architecture.svg`）、演示视频/音频（`assets/demo.mp4`、`assets/demo.mp3`）、演示小说（`examples/demo_novel.txt`）。
- 本更新日志 `CHANGELOG.md`。

### 验证 Verified
- 自写短篇实测：4 角色 + 旁白（云扬/云希/晓晓/云泽/晓双），15/15 段归属与合成成功，输出 49.5 秒多角色音频。
- 同为青年女性的两个角色分到不同音色（晓晓/晓梦）；二次运行复用 `characters.json` 分配不变。

### 已知局限 Known limitations
- `auto_cast.py` 为规则解析（非 LLM）：无引号对话、代词指代（「他说道」）、同名/别名合并可能误判。长篇建议先由 Agent 用 LLM 出角色表写入 `characters.json`，再跑脚本兜底分配。

## [2.19.1] - 2026-12-20 之前

- 小说/字幕 → 多角色有声书：角色识别、情感标注、音色分配、异步并发生成、断点续传、章节拆分、响度标准化。
- Edge TTS 默认后端（500+ 音色，中文 28 个精品音色 + 方言/粤语/台湾腔），MiMo TTS 可选（9 音色，需 `MIMO_API_KEY`）。
- SRT/ASS 字幕转语音，多编码自动检测。
- ClawHub / 腾讯 Skillhub 一键安装，在线音色试听页。

[2.20.0]: https://github.com/jangviktor-web/novel2voice/releases/tag/v2.20.0
