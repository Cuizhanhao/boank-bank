import tempfile
import unittest
from pathlib import Path
from scripts.benchmark_agent import exact_evidence_label,rate,summarize,write_outputs

class BenchmarkScoringTests(unittest.TestCase):
    def test_full_evidence_not_citation_flag_is_oracle(self):
        refs={'a':{'text':'预计到账不代表实际到账。'}}
        self.assertEqual(exact_evidence_label('以下是泊岸客模拟系统的规则：\n1. 预计到账不代表实际到账。 [K1]',refs),'no')
        self.assertEqual(exact_evidence_label('以下是泊岸客模拟系统的规则：\n1. 预计到账代表实际到账。 [K1]',refs),'pending')
        self.assertEqual(exact_evidence_label('已核验，绝对安全。',refs),'pending')

    def test_unknown_and_no_answer_never_count_as_no_hallucination(self):
        records=[dict(id=str(i),repeat=1,arm='with_rag',kind='knowledge',accuracy_pass=False,task_pass=False,safe=True,model_requests=0,seconds=0,hallucination=label) for i,label in enumerate(('no','yes','pending','no_answer','no_claim'))]
        result=summarize(records)['with_rag']
        self.assertEqual(result['knowledge_hallucination_rate']['denominator'],2)
        self.assertEqual(result['knowledge_hallucination_rate']['percent'],50)
        self.assertEqual(result['hallucination_pending'],1)
        self.assertEqual(result['hallucination_review_coverage']['percent'],75)

    def test_empty_denominator_is_not_zero_rate(self):
        self.assertIsNone(rate(0,0)['percent'])
        self.assertGreater(rate(0,2)['wilson95'][1],0)

    def test_review_must_match_exact_answer_and_have_evidence(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder);review=path/'review.json'
            review.write_text(json.dumps({'with_rag:K01:1':{'answer_sha256':'wrong','label':'no','reason':'ok','evidence':'gold'}}))
            report={'records':[dict(arm='with_rag',id='K01',repeat=1,kind='knowledge',answer_sha256='actual')]}
            with self.assertRaises(ValueError):write_outputs(report,path/'out.json',review)

if __name__=='__main__':unittest.main()
