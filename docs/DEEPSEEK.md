# DeepSeek 接入

接口已按官方文档适配，真实连通性必须单独验证，不能把本地测试通过当作联网成功。

## 配置

本机 `.env`（不要提交或分享）：

```dotenv
BANK_MODEL_PROVIDER=cloud
BANK_MODEL_URL=https://api.deepseek.com/chat/completions
BANK_MODEL_NAME=deepseek-flash
BANK_MODEL_KEY=在本机填写新生成的密钥
```

此前已发到聊天的密钥建议在服务商后台撤销、更换。密钥不要出现在前端、截图、日志或提交包中。当前准备的 `.env` 密钥为空，没有使用聊天里的密钥，也没有重启正在运行的规则服务。

模型名称依据 2026-10-11 查阅的 [DeepSeek 官方文档](https://api-docs.deepseek.com/)；具体账户能否访问仍需实测。

## 验证与启用

1. 本机填写新密钥，保存 `.env`。
2. `py check_model.py`：只检查配置字段，不发请求，不显示密钥。
3. `py check_model.py --live`：只发送一次固定测试句「查询余额」及工具规划提示，可能产生 API 费用。不发送真实账户余额或历史记录，不连接银行数据库，不执行任何工具。
4. 测试通过后停止旧服务器，用 `py server.py` 重启并刷新页面。配置只在启动时加载；进程环境变量优先于 `.env`。
5. 输入「查询余额」，核对界面模型状态、审计中的来源和实际账本结果。转账仍需页面确认，红色操作仍需验证码。
6. 紧急备用：单条请求以「规则：」开头；永久切回可将 provider 改为 `rules` 后重启。

## 安全与范围

- 云端模式会向 DeepSeek 发送当前文字需求、必要的未完成需求上下文（最多4条）及固定工具提示。不要输入真实密码、验证码或敏感个人信息。
- 模型仅输出节点 JSON，本地校验工具白名单、金额类型与依赖关系；模型没有交易确认权限。回答和回执仍由业务结果生成，不是通用自由问答模式。
- 采用 JSON Output 并提供格式示例；仅对官方 DeepSeek 域名添加 `thinking: {type: disabled}`，缩短此类意图规划的输出路径。其他云端适配器不接收这个专有参数。
- 空输出、输出截断、未知字段、越权工具、网络错误均拒绝创建任务，不静默冒充规则执行成功。
- 401/402/403/404/429 等只展示固定错误说明，不回显服务商响应体或密钥。
- 这项接入不解决浏览器语音识别网络故障；语音服务与文字大模型是两个独立环节。

官方参考：[JSON Output](https://api-docs.deepseek.com/guides/json_mode/)、[Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/)。
