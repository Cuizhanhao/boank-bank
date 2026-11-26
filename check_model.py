"""Check config; --live sends ONE fixed synthetic prompt, never executes bank tools."""
import argparse
import json
from pathlib import Path
from banking import BankError
from config import load_config
from planner import Planner


def check(live=False):
    load_config(Path(__file__).resolve().parent / '.env')
    planner=Planner()
    if not planner.status()['configured']:
        raise BankError('模型配置不完整：需要云端模式、接口、模型名称和密钥（本地 Ollama 不要求密钥）。请仅在本机填写 .env。')
    if not live:
        return {'ok':True,'live':False,'note':'配置字段已填写，尚未验证网络、密钥权限或模型可用性。'}
    nodes,source=planner.plan('查询余额')
    if source!='model' or not isinstance(nodes,list) or len(nodes)!=1 or nodes[0]['tool']!='balance' or nodes[0]['args']!={} or nodes[0]['depends_on']!=[]:
        raise BankError('模型响应未通过余额意图测试。未连接银行数据库，未执行业务。')
    return {'ok':True,'live':True,'note':'真实模型返回了有效余额查询计划；未读取账户、未执行工具、未修改账本。'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Send one fixed test prompt; may incur API usage charges.')
    args=parser.parse_args()
    try:
        print(json.dumps(check(args.live),ensure_ascii=False))
        return 0
    except (BankError,ValueError) as error:
        print(json.dumps({'ok':False,'message':str(error)},ensure_ascii=False))
        return 1


if __name__=='__main__':
    raise SystemExit(main())
