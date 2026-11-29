# fastgh

fastgh 是一组 GitHub 多镜像客户端，目标是在 GitHub 直连不稳定时，通过可配置的镜像源
回退访问仓库元数据、README、文件树、文件内容、Release 资产与归档 ZIP。

| 项目                                           | 技术               | 运行方式           | 特点                                  |
| ---------------------------------------------- | ------------------ | ------------------ | ------------------------------------- |
| [qfastgh](https://github.com/howdy213/qfastgh) | Qt 6 / C++         | 编译为桌面程序     | 配置持久化、WECore 集成、完整桌面体验 |
| [fastgh-web](web/README.md)                    | 单文件 HTML + JS   | 浏览器直接打开     | 零安装、localStorage 持久化           |
| [fastgh-py](py/README.md)                      | Python 3 + Tkinter | `python fastgh.py` | 跨平台、单文件、依赖 `requests`       |

## 内置镜像与 JSON 导入

三个实现的内置方案都只有两项：

1. **jsDelivr**：`https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}`
2. **GitHub Raw（直连）**：`https://raw.githubusercontent.com/...`，并附带
   `api.github.com`、`github.com/.../archive/{ref}.zip`、资产原始链接。

其他公共代理不会被硬编码，而是通过“导入 JSON” 加入方案列表。这样代理失效时可以随时替换，而不需要重新编译或改代码。

### 方案 JSON 格式

```json
{
  "version": 2,
  "id": "imported-proxies",
  "name": "GitHub 代理",
  "builtin": false,
  "mirrors": [
    {
      "id": "import-000",
      "name": "xxx",
      "base": "https://xxx.xxx.xxx",
      "formatFile": "{base}/{rawUrl}",
      "formatApi": "{base}/{apiUrl}",
      "formatArchive": "{base}/{archiveUrl}",
      "formatAsset": "{base}/{url}",
      "enabled": true,
      "priority": 0,
      "lastTestMs": -1,
      "lastTestOk": false,
      "lastTestNote": ""
    }
  ]
}
```

也支持方案集合：

```json
{ "schemes": [ { "name": "...", "mirrors": [ ... ] } ] }
```

字段说明：

| 字段                                 | 说明                                            |
| ------------------------------------ | ----------------------------------------------- |
| `formatFile`                         | 文件内容 URL 模板，留空表示该镜像不处理文件请求 |
| `formatApi`                          | GitHub API URL 模板，留空表示不处理 API 请求    |
| `formatArchive`                      | 归档 ZIP URL 模板，留空表示不处理归档下载       |
| `formatAsset`                        | Release 资产 URL 模板，留空表示不处理资产下载   |
| `enabled`                            | 是否参与回退                                    |
| `priority`                           | 数值越小越先尝试                                |
| `lastTestMs/lastTestOk/lastTestNote` | 最近一次测速结果，可留空                        |

### 占位符

| 占位符         | 展开值                                                       |
| -------------- | ------------------------------------------------------------ |
| `{base}`       | `mirror.base`，去掉末尾 `/`                                  |
| `{owner}`      | 仓库 owner                                                   |
| `{repo}`       | 仓库名                                                       |
| `{branch}`     | 分支，空时用 `HEAD`                                          |
| `{path}`       | 文件路径，逐段 percent-encode，保留 `/`                      |
| `{api}`        | API 路径，如 `repos/owner/repo`                              |
| `{ref}`        | 归档引用，默认同 `{branch}`，下载 Tag 时为 tag 名            |
| `{rawUrl}`     | 完整 `https://raw.githubusercontent.com/owner/repo/branch/path` |
| `{apiUrl}`     | 完整 `https://api.github.com/{api}`                          |
| `{archiveUrl}` | 完整 `https://github.com/owner/repo/archive/{ref}.zip`       |
| `{url}`        | 资产原始下载 URL                                             |

代理类镜像通常写成：

```json
{
  "formatFile": "{base}/{rawUrl}",
  "formatApi": "{base}/{apiUrl}",
  "formatArchive": "{base}/{archiveUrl}",
  "formatAsset": "{base}/{url}"
}
```

### 关于内置方案

- 内置方案由代码生成，**定义不可编辑**，但可以在本次运行中勾选/取消、调整顺序、
  测速排序。
- 导入的方案会持久化（Qt 存 `schemes/*.json`，py 存 `~/.fastgh/schemes.json`，
  web 存 `localStorage`）。

## 许可证

见子项目 LICENSE



