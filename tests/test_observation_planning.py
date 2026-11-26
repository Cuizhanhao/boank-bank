import unittest
from unittest.mock import Mock
from agent import Agent
from bank_v2 import ServiceBank
from banking import BankError


def node(tool,args=None):
    return {'id':'n1','tool':tool,'args':args or {},'depends_on':[]}


class ObservationPlanningTests(unittest.TestCase):
    def setUp(self):
        self.bank=ServiceBank(':memory:')
        self.addCleanup(self.bank.db.close)
        self.planner=Mock(provider='cloud')
        self.planner.plan.return_value=({'observe':[node('balance')]},'model')
        self.agent=Agent(self.bank,self.planner)

    def test_result_drives_amount_and_preserves_confirmation(self):
        before=self.bank.available_balance()
        def next_plan(text,history,observations):
            self.assertEqual(observations[0]['facts'],{'available_fen':before})
            return [node('transfer',{'target':'c1','amount':before//2})]
        self.planner.model_plan.side_effect=next_plan
        result=self.agent.chat('test','把可用余额的一半转给房东')
        self.assertEqual(result['plan']['amount'],before//2)
        self.assertEqual(self.bank.available_balance(),before)
        trace=result['execution_trace']
        self.assertEqual(trace['planner_source'],'model-tool-results')
        self.assertEqual([n['status'] for n in trace['steps']],['done','waiting'])
        self.agent.control('test',result['workflow_id'],'resume')
        self.planner.model_plan.assert_called_once()

    def test_observation_cannot_write(self):
        with self.assertRaises(BankError):
            self.agent.observe_for_plan('test',[node('transfer',{'target':'c1','amount':100})])
        self.assertEqual(self.bank.db.execute('SELECT count(*) FROM plans').fetchone()[0],0)

    def test_failure_leaves_no_proposal(self):
        self.planner.model_plan.side_effect=BankError('模型不可用')
        with self.assertRaises(BankError):self.agent.chat('test','把余额一半转给房东')
        self.assertEqual(self.bank.db.execute('SELECT count(*) FROM plans').fetchone()[0],0)

    def test_loop_rejected(self):
        self.planner.model_plan.return_value={'observe':[node('balance')]}
        with self.assertRaises(BankError):self.agent.chat('test','把余额一半转给房东')

    def test_changed_observation_rejected(self):
        original=self.agent.planning_facts
        count=0
        def changed(name,args):
            nonlocal count
            count+=1
            facts=original(name,args)
            if count>1:facts['available_fen']-=1
            return facts
        self.planner.model_plan.return_value=[node('transfer',{'target':'c1','amount':100})]
        with unittest.mock.patch.object(self.agent,'planning_facts',side_effect=changed):
            with self.assertRaisesRegex(BankError,'数据已变化'):
                self.agent.chat('test','把余额一半转给房东')
        self.assertEqual(self.bank.db.execute('SELECT count(*) FROM plans').fetchone()[0],0)

    def test_product_facts_minimized(self):
        facts,_=self.agent.observe_for_plan('test',[node('products')])
        product=facts[0]['facts']['products'][0]
        self.assertEqual(set(product),{'id','name','risk','min','holding_days','settlement_days','fee_note','performance'})
        self.assertEqual(set(product['performance']),{'group','start','end','nav','rate','annualized_percent','metric','simulated','source','notice'})
        self.assertTrue(product['performance']['simulated'])
        self.assertEqual(product['performance']['source'],'local_synthetic_nav_v1')


if __name__=='__main__':unittest.main()
