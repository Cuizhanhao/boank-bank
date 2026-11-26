# 测试说明

自动回归使用内存或临时数据库，不操作现有演示账户，不调用真实模型。Node.js只用于前端检查，服务运行无需Node。

## 一键检查

```powershell
py scripts/run_checks.py --output reports/verification.json
```

执行环境检查、后端unittest、静态JavaScript语法检查和Node内置测试。必需步骤失败返回非零退出码。摘要记录版本、耗时、测试数和结果，不记录密钥。缺少Node明确失败，不把未运行的前端测试计为通过。

## 单独执行

```powershell
py -m unittest discover -s tests -q
node --test tests/*.test.js
py -m unittest discover -s tests -p test_security_upgrade.py -v
py -m unittest discover -s tests -p test_transfer_password.py -v
py -m unittest discover -s tests -p test_http.py -v
```

## 用例分组

| 文件或组 | 主要验收点 |
|---|---|
| test_banking.py、test_v2.py、test_p0*.py | 权限、账本、确认和预约 |
| test_http.py | 来源、会话、重放、本地账户及业务接口 |
| test_security_upgrade.py | 参数绑定、旧码失效、受限计算、补偿事务与幂等 |
| test_transfer_password.py、test_common_services.py | 黄色密码、红色挑战、敏感查询和流水 |
| test_agent_loop.py、test_observation_planning.py | 观察预算、事实驱动与真实执行轨迹 |
| test_workflow_navigation.py、workflow-navigation.test.js | 多任务逐项推进、具名下一步、会话绑定、重复点击、暂停恢复、刷新恢复及交易确认隔离 |
| test_spoken_upgrade.py | 中文金额、否定式改口、暂停撤销授权、日期/预约约束、产品查询、敏感入口与金额来源渲染 |
| test_banking_guidance.py | 陌生银行业务建议、受限模型输出、未知工具与空提案、隐私设置、原待办及验证码保留、无授权不执行 |
| test_planner_repair.py、test_intent_conditions.py | 有界修复及条件保护 |
| test_dialogue*.py、test_card_context.py | 多轮、改口、话题切换和卡片上下文 |
| test_assessment*.py、test_risk_questionnaire.py | 测评记录、有效期、版本及风险保护 |
| test_assistant_services.py、test_wealth_expansion.py | 预算、备用金、期限与产品筛选 |
| test_transfer_ocr.py、transfer-image.test.js | OCR字段提取与人工核对 |
| test_judge_data.py、test_demo_expenses.py | 新库样本、消费与账本平衡 |
| test_judge_launcher.py | 配置原子保存、Key不入命令参数、模型检测失败、旧库保留、端口与进程归属、启动器锁、GUI构造 |
| test_package_submission.py | 文件白名单、敏感格式扫描、清单及篡改检测 |
| *.test.js | 排版、词条、业务卡片、语音与操作协助 |

`risk_fixtures.py`和`ocr_fixture.ps1`是测试辅助。测试项可能包含多个断言，数量不等于独立攻击用例数。

## 模型评测 可选

先按[DEPLOYMENT.md](DEPLOYMENT.md)准备自己的服务。以下命令会产生模型API用量，不确认资金操作：

```powershell
py check_model.py --live
py live_evaluation.py --live --output reports/live-evaluation.json
py evaluate_agent_loop.py
```

最后一项按脚本设计直接调用已配置模型，运行前确认配置和API用量。独立内存账户的规划评测不等于真实银行认证或到账测试。报告可能包含测试文字和模型解释，提交前检查；打包器默认不加入自生成reports目录。

源码包`docs/evidence/`只保留指定历史小样本报告。15例与20例集合不同，且含规则及模型混合参与，不能称为模型通用准确率100%。

## 设备验收与边界

源码包可在独立临时目录再次核验和测试：

```powershell
py scripts/verify_release.py submission/source/实际文件名.zip --output reports/release-verification.json
```

该命令解压、检查清单、重跑离线测试、生成新评审库，并在临时端口验证健康接口、首页与余额查询。只终止自身测试进程，不改现有服务和数据库；不提交资金确认。使用已解压副本时，将参数替换为原ZIP的实际路径。

自动化不能证明实际麦克风、扬声器、Windows OCR引擎及移动端兼容。按[DEMO-ACCEPTANCE.md](DEMO-ACCEPTANCE.md)检查。当前不包含真实认证、银行回执对账、通用代码逃逸及第三方渗透测试。
