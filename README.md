# Kezknowables-Skills

[English](#english) · [简体中文](#简体中文) · [MIT License](LICENSE)

## English

A collection of reusable AI agent skills by [可知 Kez](https://github.com/Kezknowable0627). Each skill gives your agent a way to handle a recurring task, so you can start a new chat without explaining the whole process again.

**One folder per skill.** Browse the catalog, read the instructions, and install just the folders you need.

### Skill catalog

| Skill | When to use it | Instructions |
| --- | --- | --- |
| [Learn for Fun](learn-for-fun/) | Practice a new skill with short exercises tailored to your goals and experience. Save your progress between chats. | [SKILL.md](learn-for-fun/SKILL.md) |

### Install a skill

1. [Download the repository as a ZIP](https://github.com/Kezknowable0627/Kezknowables-Skills/archive/refs/heads/main.zip) and unzip it.
2. Open the extracted folder. Copy the **entire folder** for the skill you want into your agent's skills directory. Keep any scripts and reference files alongside `SKILL.md`.
3. Start a new chat and select the skill by name. In Codex, you can also type `$` and choose it from the list.

For example, a user-level Codex installation of Learn for Fun should have its entry file at `~/.agents/skills/learn-for-fun/SKILL.md`.

### Before you run a skill

Open its `SKILL.md` to see when it applies, what it does, and which tools it uses. Check the `scripts/` folder for local code and `references/` for supporting material, where available. Requirements vary by skill.

[Report a problem or suggest a skill](https://github.com/Kezknowable0627/Kezknowables-Skills/issues). For a bug report, include the skill name, the client you used, what you expected, and what happened. Remove private information from any examples.

---

## 简体中文

这里收录了[可知 Kez](https://github.com/Kezknowable0627) 整理的 AI Agent 技能。把经常要向 AI 交代的做事方法写进 Skill，下次开新对话，选中它就能沿用这套方法。

**一个文件夹对应一个技能。** 先看目录，找到适合自己的用法，按需安装。

### 技能目录

| 技能 | 适合什么时候用 | 使用说明 |
| --- | --- | --- |
| [Learn for Fun](learn-for-fun/) | 想边做边学时，教练会根据你的基础和目标安排小练习，记录进度，方便下次接着学。 | [SKILL.md](learn-for-fun/SKILL.md) |

### 安装方法

1. [下载仓库 ZIP 压缩包](https://github.com/Kezknowable0627/Kezknowables-Skills/archive/refs/heads/main.zip)并解压。
2. 打开解压后的目录，选中需要的技能，**将它的整个文件夹**复制到客户端的技能目录。保留 `SKILL.md` 和同目录下的脚本、参考资料。
3. 新开一个对话，按名称选择技能。在 Codex 里也可以输入 `$`，从列表中选择。

以 Codex 为例，给当前用户安装 Learn for Fun 后，入口文件应位于 `~/.agents/skills/learn-for-fun/SKILL.md`。

### 使用前看哪里

先读技能目录里的 `SKILL.md`，了解适用场景、工作流程和需要的工具。如果目录中还有 `scripts/` 和 `references/`，可以分别查看会在本机运行的脚本和配套参考资料。具体运行条件以各技能的说明为准。

欢迎[反馈问题或提议新技能](https://github.com/Kezknowable0627/Kezknowables-Skills/issues)。反馈问题时，请写明技能名称、使用的客户端、预期结果和实际表现。附上示例前，请先删去个人信息。
