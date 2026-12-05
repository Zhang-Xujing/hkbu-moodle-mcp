# HKBU Moodle MCP

在本机 Codex 中通过 HKBU Moodle 的官方移动端 API 读取已注册课程、课程章节、作业说明和附件。

## 登录

1. 双击同目录的 `Sign in to HKBU Moodle.cmd`。
2. 在新开的 Edge 窗口选择 **HKBU Staff/Student Login**，完成学校的登录和二次验证。
3. 等窗口自动关闭。Moodle 访问令牌保存在本机的 Windows 凭据管理器。令牌过期时，重新打开登录启动器。
4. 在 Codex 中输入「用 HKBU Moodle MCP 列出我的课程」。也可以输入「查看 Moodle 课程 124695 的章节和作业」，前提是你的账号有权访问该课程。

打开课程附件时，工具会把文件保存到本机下载缓存，并返回原始文件名和本地路径。每份附件上限为 64 MiB。作业日期显示 Moodle 发布的课程截止时间，时区为香港时间。

## 在另一台 Windows 电脑安装

需要 Python 3.11 或更高版本、Microsoft Edge 和 Codex。在此目录打开 PowerShell。

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
$moodlePython = (Resolve-Path .\.venv\Scripts\python.exe).Path
$moodleServer = (Resolve-Path .\server.py).Path
codex mcp add hkbu_moodle -- $moodlePython -B $moodleServer
```

注册后，在 Codex 的 **Settings → MCP servers** 选择 **Restart** 以加载工具。

接口与配置文档。 [Moodle 移动端浏览器登录](https://moodledev.io/general/app/development/network-debug) · [Codex STDIO MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=app)
