# 部署说明

适用版本：1.0-local，2026-10-25。服务默认仅监听127.0.0.1，使用虚构账户和本地模拟资金。

Windows推荐直接双击`评委快速启动.cmd`。图形窗口完成模型配置、可选连接检测、独立数据初始化与浏览器打开；说明见[QUICK-START.md](QUICK-START.md)。下方命令是手动部署方式，使用的默认`bank.sqlite3`与启动器专用`judge-review.sqlite3`相互独立。

## 环境

| 组件 | 要求 | 用途 |
|---|---|---|
| Python | 建议3.11+；本次实测3.14 | 服务、SQLite和后端测试 |
| Node.js | 20+；本次实测24 | 前端检查和测试；运行服务不需要Node |
| 浏览器 | 现代桌面浏览器 | 页面和可选语音 |
| Windows | OCR所需 | 需要Windows OCR及相应语言包 |

核心应用和Python测试仅使用标准库，无需pip安装。前端为原生HTML/CSS/JavaScript，无需npm install或构建。其他系统可用文字业务，OCR明确提示不可用；计算进程的操作系统资源限制无法建立时会拒绝计算。

## 解压和完整性

```powershell
Get-FileHash -Algorithm SHA256 .\boanke-bank-agent-日期时间.zip
Expand-Archive -LiteralPath .\boanke-bank-agent-日期时间.zip -DestinationPath .\review
Set-Location .\review\boanke-bank-agent
py verify_package.py
```

将ZIP摘要与旁边`.sha256`文件比较。`verify_package.py`检查清单文件是否缺失或改动。源码包不包含模型密钥、数据库、运行日志或备份。

## 配置

在全新副本执行：

```powershell
Copy-Item -LiteralPath .env.example -Destination .env
```

已有`.env`则手动编辑，不覆盖。默认provider为rules，无外部模型调用。环境变量优先于配置文件；配置仅在启动时加载，修改后须重启。

| 字段 | 说明 |
|---|---|
| BANK_MODEL_PROVIDER | rules、cloud或ollama |
| BANK_MODEL_URL | HTTPS Chat Completions完整地址，或本机Ollama `/api/chat`地址 |
| BANK_MODEL_NAME | 当前服务账户实际可用或已安装的模型 |
| BANK_MODEL_KEY | 只在本机填写，不加入提交包 |

云端配置示例；自行替换模型名并填入自己的有效密钥：

```dotenv
BANK_MODEL_PROVIDER=cloud
BANK_MODEL_URL=https://api.deepseek.com/chat/completions
BANK_MODEL_NAME=YOUR_AVAILABLE_MODEL
BANK_MODEL_KEY=
```

本机模型示例：

```dotenv
BANK_MODEL_PROVIDER=ollama
BANK_MODEL_URL=http://127.0.0.1:11434/api/chat
BANK_MODEL_NAME=YOUR_INSTALLED_MODEL
BANK_MODEL_KEY=
```

本项目不会安装Ollama或下载模型。规则模式可先验收环境，但表达范围有限。现场展示模型理解需切换到已验证的模型配置。云端失败不会静默伪装为成功；单条备用请求可加“规则：”前缀。

## 初始化评审样本

首次启动前运行：

```powershell
py prepare_judge_demo.py --create-judge-data
```

生成100万元可用余额、4位收款人、前三个完整月及本月收支、2项订阅和7万元初始化持仓；测评、待办及聊天为空。程序拒绝覆盖已有文件，不创建备份。若跳过初始化直接启动，服务会建立另一套基础样本。

已有数据库时可使用新文件和不同端口，无需删除原库：

```powershell
py prepare_judge_demo.py --create-judge-data --database data/judge-review.sqlite3
py server.py --port 8766 --database data/judge-review.sqlite3
```

不要在服务运行时重置其数据库。新样本明细见[JUDGE-DEMO-DATA.md](JUDGE-DEMO-DATA.md)。

## 启动和停止

```powershell
py server.py
```

访问`http://127.0.0.1:8765/`；终端Ctrl+C停止。也可使用`.\start.ps1 -Port 8765`，支持`-Database data/judge-review.sqlite3`。启动器不修改PowerShell执行策略；被本机限制时直接用Python命令。

服务默认只监听本机。首页加载和服务重启清理对话及理解上下文，账本、持仓、办理记录及审计仍保留。演示时避免多个页面并行使用同一公共账户。

## 服务和模型检查

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/health
py check_model.py
py check_model.py --live
```

健康接口证明服务可达，不能证明模型已成功调用。`check_model.py`仅检查模型配置完整性；规则模式无需运行。`--live`发送一条固定规划请求，可能产生API费用，不读取银行账户或确认交易。更多评测见[TESTING.md](TESTING.md)。

## 常见问题

| 现象 | 处理 |
|---|---|
| 页面打不开 | 确认终端出现Local地址，端口与浏览器一致 |
| 端口被占用 | 换`--port 8766`，不要结束不明进程 |
| 初始化提示文件存在 | 换新的数据库文件名，不覆盖原库 |
| 模型未创建任务 | 按错误信息核对provider、地址、模型和密钥权限；修改后重启 |
| 会话失效 | 重新打开首页；先核对待办，不直接重复付款 |
| OCR不可用 | 检查Windows及OCR语言包、PNG/JPEG大小，或手动填写 |
| 语音连接失败 | 检查浏览器与麦克风权限；可文字输入，与模型连接分开排查 |
| 公式被拒绝 | 仅允许指定算术语法；隔离资源不可用也会拒绝 |
| 结果不确定 | 核实最新状态或办理记录，不能因超时就补转 |
| 没有py命令 | 用已安装的python命令替换文档中的py |

## 正式接入边界

当前无真实银行、真实MFA、正式实名、外部审计存证、生产TLS网关或多副本一致性保证。不要直接改为公网监听。风险及整改要求见[SECURITY.md](SECURITY.md)和随包Word安全自评报告。
