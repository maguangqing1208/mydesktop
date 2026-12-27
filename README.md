# MyDesktop · Bot / Agent Registry + Personal Knowledge Base

MyDesktop 是以 **Bot 和 Agent 为资产，而不是代码或 Skills** 的个人 AI 工作空间。该项目包含一个可运行的单用户 MVP，使用 Python 3.10+ 标准库、SQLite 和原生 HTML/CSS/JS，无需额外依赖。

## 快速启动

```bash
# Linux / macOS
git clone https://github.com/maguangqing1208/mydesktop.git
cd mydesktop
export MYDESKTOP_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
# 安全保存密钥，供浏览器登录及 API 调用；不要提交到 Git。
python app.py
```

Windows PowerShell:

```powershell
$env:MYDESKTOP_KEY = python -c "import secrets; print(secrets.token_urlsafe(32))"
python app.py
```

打开 http://127.0.0.1:8000 并输入访问密钥（当前终端可用 `echo $env:MYDESKTOP_KEY` 或 `echo "$MYDESKTOP_KEY"` 查看）。SQLite 自动持久化到 `mydesktop.sqlite3`。不要将该数据库、访问密钥或真实 Agent 配置上传到 GitHub。

## 使用方式

### Agent / Bot 仓库

1. 新建资产，填写名称、类型、版本、所属平台、原始链接、模型、指令、工具名称和标签。只有已有链接时，可以只登记链接及元数据。
2. 创建新版本，已有版本不可覆盖。所有版本默认私有。
3. 经审阅后主动点「发布」，得到随机分享链接 `/s/<token>`。可查看、下载清单，也可直接复制公开安装地址 `/api/public/<token>/download`。分享链接持有者可以阅读完整清单。
4. 新平台可 GET 安装地址获取 JSON，或者下载后映射到自己的 Agent 配置。MyDesktop 的「导入」支持 分享链接 / JSON 文字 / JSON 文件，默认导入为私有资产。外部来源必须支持 CORS，服务器不会代为抓取任意链接。
5. 撤销分享将使旧链接立即失效。已下载的副本无法收回。删除资产会删除全部版本和分享链接。

### 个人知识库

新建或编辑笔记、设定分类（如「SMC/RBPF」「量化金融」「论文」「AI Agent」）、添加标签、保存全文和来源 URL。支持本地检索、删除、JSON 导出，笔记不提供公开分享端点。

通过「跨平台连接」页面的书签工具：把链接拖到书签栏，在 ChatGPT、Claude、Gemini 等网页选中文本后点击书签，打开 MyDesktop 预填表单，确认后才保存。单次截取最多 12,000 字符。部分网页的 CSP 会阻止书签脚本，可改用浏览器扩展或手动复制。

#### Chrome / Edge 扩展（开发者模式）

在浏览器打开 `chrome://extensions` 或 `edge://extensions`，开启开发者模式，选择「加载已解压的扩展程序」，选择项目中的 `browser-extension`。点击扩展图标配置 MyDesktop 站点地址。

- 选中 AI 回答后右键「保存选中文字到 MyDesktop」。
- 在 Bot/Agent 页面或链接上右键「将此页面登记为 Bot / Agent」，预填来源链接与名称。你仍需补充有权复制的配置。
- 扩展无需读取所有网页权限，不存储访问密钥，不会后台收集对话。选中的内容通过 URL fragment 传到本地确认页，不写入服务端访问日志；它仍可能短暂出现在浏览器历史中，请避免剪藏敏感内容。
- 远程站点要求 HTTPS。未配置地址时先打开设置页。

## 跨平台协议与 API

统一清单 `mydesktop.agent/v1` 是本项目定义的开放 JSON 交换格式，不是某个商业平台的官方标准。接入方实现适配器即可推送或读取。不执行任意代码、不打包凭证，工具名称仅为依赖描述。

```json
{
  "schema": "mydesktop.agent/v1",
  "kind": "agent",
  "name": "SMC Research Agent",
  "version": "1.0.0",
  "description": "Research paper assistant",
  "source_platform": "Custom",
  "source_url": "https://example.org/agent",
  "instructions": "Explain the assumptions of particle filters.",
  "model": "your-model",
  "tools": ["paper_search"],
  "tags": ["SMC", "RBPF"]
}
```

外部平台可以用 Bearer 密钥通过 JSON API 推送；密钥只放安全凭据存储中，不放 URL。浏览器操作采用 HttpOnly Cookie + 自定义请求头，私有 API 不开启 CORS，公开清单允许跨域 GET。下面示例在启动项目的终端使用：

```bash
curl -X POST http://127.0.0.1:8000/api/assets \
  -H "Authorization: Bearer $MYDESKTOP_KEY" -H "Content-Type: application/json" \
  -d '{"schema":"mydesktop.agent/v1","kind":"bot","name":"Research Bot","version":"1.0.0"}'

curl -X POST http://127.0.0.1:8000/api/notes \
  -H "Authorization: Bearer $MYDESKTOP_KEY" -H "Content-Type: application/json" \
  -d '{"title":"RBPF","body":"Marginalize conditional tractable states","collection":"Research","tags":["SMC"]}'
```

| 方法 | 地址 | 用途 |
|---|---|---|
| GET/POST | /api/assets | 列出/推送私有资产 |
| POST | /api/assets/{id}/versions | 创建新的不可覆盖版本 |
| POST/DELETE | /api/assets/{id}/share | 发布/撤销指定版本，JSON body: {"version":"1.0.0"} |
| DELETE | /api/assets/{id} | 删除资产 |
| GET | /api/public/{token}/download | 公开 JSON 下载 |
| GET/POST | /api/notes | 列出/推送笔记 |
| PUT/DELETE | /api/notes/{id} | 编辑/删除笔记 |

也可预填 UI：`/#clip=<URL-encoded JSON note>`、`/#agent=<URL-encoded JSON draft>`、`/#import=<URL-encoded public manifest URL>`。需要用户确认。不要把密钥或其他秘密嵌入 URL。

## 运行、测试与部署边界

```bash
python -m unittest discover -s tests -v
node --check static/app.js
```

- 本地默认只绑定 127.0.0.1。跨设备或其他平台访问，需要自己部署到 HTTPS 主机，将 TLS 交给反向代理并启动 `python app.py --host 127.0.0.1 --secure-cookie`；代理必须限制请求体、连接和请求速率。注意配置防火墙、备份持久化 SQLite，并安全管理访问密钥。该标准库 HTTP 服务仅用于 MVP，不建议直接暴露公网。
- 单用户模式；访问密钥拥有整个工作区的读写权限，并非独立的多用户账号、组织权限或细粒度 API tokens。不应把主密钥交给不可信平台。更换密钥会使旧会话失效。
- 公开链接不会自动公开笔记。发布者必须审核完整清单和源 URL（可能包含敏感查询参数）；现有凭据字段检查并非全面的秘钥检测。只登记有权限复制的内容。
- 本项目不是任意 Agent 的可执行镜像。ChatGPT GPTs、Claude、Gemini、Coze 等闭源平台的私有系统配置、文件、插件和运行环境不能从普通分享链接自动提取；需要平台授权导出 API 或用户提供配置。目标平台自动创建原生 Agent 需要各自官方适配，当前提供中立 JSON 接口和来源链接，而非宣称所有平台一键安装。
- SQLite 搜索目前由前端进行关键词匹配，适用于较小的个人知识库；未包含向量检索、RAG、PDF 解析、团队权限或运营级托管。这些是下一阶段工作。
