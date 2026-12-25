# 财务运营分析系统 0.2.5

- 修复 `0.2.3` 客户端只从 GitHub 下载升级包时因传输中断而出现 SHA-256 校验失败的问题。
- 兼容字段 `download_url` 与 `single_download_url` 改指向 Gitee，让旧客户端也能直接使用稳定的 Gitee Release。
- 新增 `github_download_url` 与 `github_single_download_url`，新版继续支持 Gitee 优先、GitHub 回退。
- 升级候选在下载失败、文件损坏或哈希不一致时切换下一个地址，并清理失败的临时文件。
- 继续同时发布单文件版、快捷包、安装版、升级包和更新清单。

