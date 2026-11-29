# fastgh-web

fastgh-web 是 fastgh 的单文件 Web 实现：一个 `index.html`，包含 HTML、CSS 和
JavaScript，直接用浏览器打开即可使用。

## 功能

- 输入 `owner/repo`、GitHub 链接或 `owner/repo@branch`。
- 仓库信息、README、文件树、文件内容、Releases、资产下载、分支/Tag ZIP 下载。
- 镜像方案：
  - 内置只有 jsDelivr 与 GitHub Raw 直连。
  - 通过“导入 JSON”加入其他代理。
  - 方案下拉切换、导出当前方案、删除导入方案、恢复默认。
  - 镜像启用/禁用、上移/下移、单个/全部测速、测速后自动排序。
- 状态持久化：`localStorage`，key 为 `fastgh.state.v1`。

## 使用

1. 浏览器打开 `index.html`。
2. 在“仓库”输入框输入 `octocat/Hello-World`，点击“加载”。
3. 如需使用代理，点击“导入 JSON”，选择 `gh-proxies.json`。
4. 在镜像表格中勾选/测速，文件树和 README 会自动按启用镜像回退。

## CORS 与限制

浏览器受同源策略限制，能否请求取决于镜像是否返回
`Access-Control-Allow-Origin`：

- `raw.githubusercontent.com`：支持 CORS。
- `cdn.jsdelivr.net`：支持 CORS。
- `api.github.com`：支持 CORS，但未认证请求限制为 60 次/小时。
- 多数公共 gh 代理：大部分不支持 CORS；失败时换一个代理，或改用 Qt/py 版。

因此：

- 文件内容、README、文件树、Releases 在直连可用时通常没问题。
- 如果所有镜像都因 CORS 失败，状态栏会显示错误。
- 下载 ZIP/资产通过新标签页打开代理 URL，浏览器是否直接下载取决于响应头。

## 内置方案

内置方案由代码生成，启用/优先级/测速结果不写入 `localStorage`；导入的方案会持久化。
“恢复默认”会清空 `localStorage` 并重新生成内置方案。

## 许可证

本项目采用 GPLv3 许可证，详情参见 [LICENSE](LICENSE) 文件。