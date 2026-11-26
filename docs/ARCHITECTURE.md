# 架构与源码导航

浏览器经本地HTTP服务提交需求。Agent结合会话上下文调用Planner；模型返回追问、观察请求或JSON节点。工具提供事实，计划经校验后存为DAG，查询自动执行，受控业务等待确认验证。余额、流水、持仓、预约及审计存于SQLite。

| 代码 | 职责 |
|---|---|
| server.py、accounts.py | 接入、会话、账户隔离与请求幂等 |
| planner.py | rules/cloud/ollama、25项白名单、参数及DAG校验 |
| agent.py | 观察规划、持久化推进、暂停恢复及结果核验 |
| business_context.py、dialogue_focus.py | 多轮补参、改口、话题切换 |
| banking.py、bank_v2.py、bank_p1.py | 账本、权限、敏感服务及业务 |
| birthday.py、workflow_rollback.py | 预约预留、补偿及快照确认 |
| assistant_services.py、risk_assessment.py | 收支、目标、健康检查和20题测评 |
| record_queries.py、assessment_query.py、transaction_queries.py | 记录、测评及交易筛选 |
| formula_sandbox.py、formula_worker.py、sandbox_limits.py | 受限计算及资源隔离 |
| transfer_ocr.py、ocr_windows.ps1 | Windows本地识别及字段提取 |
| static/ | 原生前端、确认卡片、语音和跨页面协助 |
| tests/、scripts/run_checks.py | 隔离测试与一键验证 |

观察最多3轮、6项查询，每轮最多3项；在循环边界检查60秒预算，单次模型请求25秒超时。合并最多8节点，写节点必须明确先后。执行器依次处理就绪节点，不是任意代码或通用并行平台。

详细架构图、算法和边界见`submission/泊岸客银行智能体技术设计文档.docx`。数据初始化和重置脚本不属于模型工具。
