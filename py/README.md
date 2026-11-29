# fastgh-py

fastgh-py 是 fastgh 的 Python 3 / Tkinter 实现，单文件 `fastgh.py`，依赖
`requests`。

> 可以将后缀名改为 .pyw，现保持 .py 是为显示错误信息

## 功能

- 输入 `owner/repo`、GitHub 链接或 `owner/repo@branch`。
- 仓库信息、README、文件树、文件内容、Releases、资产下载、分支/Tag ZIP 下载。
- 镜像方案：
  - 内置只有 jsDelivr 与 GitHub Raw 直连。
  - 通过“导入 JSON”加入其他代理（兼容 `gh-proxies.json`）。
  - 方案下拉、导出当前方案、删除导入方案、重载。
  - 镜像启用/禁用、上移/下移、单个/全部测速、测速后自动排序。
- 下载弹窗：显示文件、镜像、链接、进度、速度，支持取消。
- 状态持久化：`~/.fastgh/schemes.json`（Windows 为
  `%USERPROFILE%\.fastgh\schemes.json`）。

## 运行

```bash
pip install requests
python fastgh.py
```

## 许可证

本项目采用 GPL-3.0-or-later 许可证，详情参见 [LICENSE](LICENSE) 文件。

第三方许可证：

- requests: [Apache License 2.0](licenses/Apache-2.0.txt)
- Python: [Python Software Foundation License](https://docs.python.org/3/license.html)