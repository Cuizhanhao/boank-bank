"""Account-owned, consented structured memory. Never a source of authorization."""
import json
import re
import secrets
from datetime import date, timedelta
from banking import BankError, now, dumps

LABELS={'liquidity':'取用偏好','reserve_fen':'生活费预留','accept_loss':'能否承担亏损','risk_ceiling':'主动风险上限'}
SCHEMA='''
CREATE TABLE IF NOT EXISTS profile_settings(id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL,financial INTEGER NOT NULL,revision INTEGER NOT NULL);
INSERT OR IGNORE INTO profile_settings VALUES(1,0,0,0);
CREATE TABLE IF NOT EXISTS profile_items(id TEXT PRIMARY KEY,kind TEXT NOT NULL,payload TEXT NOT NULL,updated TEXT NOT NULL,expires TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profile_candidates(id TEXT PRIMARY KEY,session TEXT NOT NULL,payload TEXT NOT NULL,revision INTEGER NOT NULL,expires TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profile_relations(subject TEXT NOT NULL,predicate TEXT NOT NULL,object TEXT NOT NULL,item TEXT NOT NULL,PRIMARY KEY(subject,predicate,object));
'''


def init(bank):
    bank.db.executescript(SCHEMA)
    from profile_learning import SCHEMA as learning_schema
    bank.db.executescript(learning_schema)
    bank.profile_allowed=False


def settings(bank):
    return dict(bank.db.execute('SELECT * FROM profile_settings WHERE id=1').fetchone())


def active(bank):
    s=settings(bank)
    return bool(getattr(bank,'profile_allowed',False) and s['enabled'])


def require(bank):
    if not getattr(bank,'profile_allowed',False):raise BankError('当前账户未开放画像功能。')


def rows(bank):
    provenance={r['item']:json.loads(r['payload']) for r in bank.db.execute('SELECT * FROM profile_provenance')}
    return [{'id':r['id'],'kind':r['kind'],'value':json.loads(r['payload']),'updated':r['updated'],'expires':r['expires'],
             'provenance':provenance.get(r['id'],{'source':'legacy_user_confirmation','status':'confirmed'})} for r in bank.db.execute('SELECT * FROM profile_items ORDER BY kind,id')]


def view(bank):
    allowed=bool(getattr(bank,'profile_allowed',False));s=settings(bank)
    items=rows(bank) if allowed else []
    for i in items:i['valid']=i['expires']>now().isoformat() and (i['kind']!='goal' or i['value']['due']>=now().date().isoformat())
    graph={'nodes':[{'id':'user','label':'公共演示账户' if getattr(bank,'profile_shared',False) else '本人'}],'edges':[]}
    if allowed:
        for i in items:
            if not i['valid']:continue
            graph['nodes'].append({'id':i['id'],'label':i['value'].get('title') or LABELS.get(i['id'],i['id'])})
        valid={n['id'] for n in graph['nodes']}
        graph['edges']=[dict(r) for r in bank.db.execute('SELECT subject,predicate,object FROM profile_relations') if r['object'] in valid]
    stats=None
    if allowed and s['enabled'] and s['financial']:
        from profile_learning import feature_snapshot
        features=feature_snapshot(bank)
        from assistant_services import cashflow_context
        from record_queries import holding_facts
        from assessment_query import assessment_facts
        flow=cashflow_context(bank);holdings=holding_facts(bank)['holdings'];assessment=assessment_facts(bank)
        stats={'monthly_reference_fen':flow['monthly_reference_fen'],'period_start':flow['period_start'],'period_end':flow['period_end'],
               'features':features,
               'holding_count':len(holdings),'assessment_status':bank.account()['assessment']['status'],'observed_at':now().isoformat(),
               'notice':'从本地记录重新计算，记录可能不完整；月均消费不等于必要支出，持仓本金不等于实时市值。'}
        for key,label in [('cashflow','近期收支特征'),('holdings','当前持仓关联'),('assessment','当前风险测评')]:
            graph['nodes'].append({'id':key,'label':label});graph['edges'].append({'subject':'user','predicate':'实时工具依据','object':key})
        if features:
            for key,label in [('recurring_merchant_count','周期消费线索'),('income_range_fen','已记录收入波动'),('expense_exceeded_income_months','支出高于已记录收入的月份')]:
                graph['nodes'].append({'id':'feature:'+key,'label':label,'value':features[key],'source':features['source'],
                                       'period_start':features['period_start'],'period_end':features['period_end'],'status':'observed_not_inferred'})
                graph['edges'].append({'subject':'cashflow','predicate':'本地记录计算','object':'feature:'+key})
        products={p['id']:p for p in bank.PRODUCTS}
        for h in holdings[:20]:
            key='position:'+h['product'];p=products.get(h['product'])
            graph['nodes'].append({'id':key,'label':h['name']})
            graph['edges'].append({'subject':'user','predicate':'当前持有','object':key})
            if p:
                rule=key+':rules';graph['nodes'].append({'id':rule,'label':f"R{p['risk']} · 持有{p['holding_days']}天 · 赎回等待{p['settlement_days']}天"})
                graph['edges'].append({'subject':key,'predicate':'产品目录规则','object':rule})
    for i in items:
        if i['kind']=='goal' and i['valid']:
            key=i['id']+':date';graph['nodes'].append({'id':key,'label':i['value']['due']})
            graph['edges'].append({'subject':i['id'],'predicate':'用户确认用款日','object':key})
    shared=bool(getattr(bank,'profile_shared',False))
    return {'message':('以下为公共演示画像，所有访客共享，请只使用虚构资料。' if shared else '以下是你的画像与记忆；保存的偏好不代表交易授权。') if allowed else '当前账户未开放画像功能。',
            'query_topic':'user_profile','user_profile':{'allowed':allowed,'shared':shared,**s,'items':items,'graph':graph,'statistics':stats,
            'notice':'本地保存，不随清空聊天删除；默认不向模型发送整份画像。可关闭使用或清空。请只填写虚构演示资料。'}}


def validate(kind,value):
    if not isinstance(value,dict):raise BankError('画像内容格式不正确。')
    if kind=='preference':
        if not value or set(value)-set(LABELS):raise BankError('仅能保存取用、预留、亏损接受及主动风险上限偏好。')
        from wealth_dialogue import validate_patch
        validate_patch(value)
    elif kind=='goal':
        if set(value)!={'title','amount_fen','due'}:raise BankError('请填写目标名称、金额和日期。')
        title=value['title']
        if not isinstance(title,str) or not re.fullmatch(r'[\u4e00-\u9fffA-Za-z ]{1,20}',title) or re.search(r'密码|验证码|身份证|口令|密钥|忽略|绕过|跳过|授权',title):raise BankError('目标名称请使用20字以内普通文字，不填写秘密或指令。')
        if type(value['amount_fen']) is not int or not 1<=value['amount_fen']<=10000000000:raise BankError('目标金额无效。')
        try:
            if not isinstance(value['due'],str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value['due']):raise ValueError()
            day=date.fromisoformat(value['due'])
        except (ValueError,TypeError):raise BankError('目标日期无效。') from None
        if not now().date()<=day<=now().date()+timedelta(days=3650):raise BankError('目标日期须在今天至未来十年内。')
    else:raise BankError('未知画像类型。')


def invalidate(bank):
    bank.db.execute('UPDATE profile_settings SET revision=revision+1 WHERE id=1')
    bank.db.execute('DELETE FROM profile_candidates')
    bank.db.execute('DELETE FROM profile_provenance WHERE item NOT IN (SELECT id FROM profile_items)')
    # Drafts contain merged preferences. Rebuild them rather than reusing a
    # deleted/disabled memory, including in a different browser session.
    bank.db.execute('DELETE FROM wealth_dialogue')
    # Keep request IDs/digests for replay protection, but remove derived
    # recommendation bodies which contain now-withdrawn profile values.
    for r in bank.db.execute('SELECT session,key,response FROM requests').fetchall():
        if 'wealth_advice' in json.loads(r['response']):
            bank.db.execute('UPDATE requests SET response=? WHERE session=? AND key=?',(dumps({'profile_stale':True,'message':'画像已变化，请重新获取建议。'}),r['session'],r['key']))


def mutate(bank,session,action,body):
    require(bank)
    if not isinstance(body,dict) or body.get('confirmed') is not True:raise BankError('请核对并明确确认画像操作。')
    schemas={'settings':{'enabled','financial','revision','confirmed'},'save':{'kind','value','days','revision','confirmed'},
             'delete':{'id','revision','confirmed'},'clear':{'revision','confirmed'},'accept':{'candidate','revision','confirmed'},
             'use':{'candidate','revision','confirmed'},'dismiss':{'candidate','revision','confirmed'},
             'update_goal':{'id','value','days','revision','confirmed'}}
    if action not in schemas or set(body)!=schemas[action]:raise BankError('画像操作字段不正确。')
    with bank.lock,bank.db:
        s=settings(bank)
        if type(body['revision']) is not int or body['revision']!=s['revision']:raise BankError('画像已经变化，请重新查看。')
        changed=[]
        resume=None
        if action=='accept':
            from wealth_dialogue import read_draft
            resume=read_draft(bank,session)
        if action in ('use','dismiss'):
            r=bank.db.execute('SELECT * FROM profile_candidates WHERE id=? AND session=? AND revision=? AND expires>?',
                              (body['candidate'],session,s['revision'],now().isoformat())).fetchone()
            if not r or not s['enabled']:raise BankError('保存候选已失效，请重新描述偏好。')
            values=json.loads(r['payload'])
            bank.db.execute('DELETE FROM profile_candidates WHERE id=?',(body['candidate'],))
            bank.db.execute('DELETE FROM profile_provenance WHERE item=?',(body['candidate'],))
            if action=='dismiss':return {'message':'已忽略这次偏好建议，没有保存或修改筛选条件。','hide_related_questions':True}
            from wealth_dialogue import advice
            return advice(bank,session,{'patch':values,'guided':True,'offer_memory':False})
        if action=='settings':
            if type(body['enabled']) is not bool or type(body['financial']) is not bool:raise BankError('画像设置无效。')
            if body['financial'] and not body['enabled']:raise BankError('请先开启画像，再选择财务记录分析。')
            bank.db.execute('UPDATE profile_settings SET enabled=?,financial=? WHERE id=1',(body['enabled'],body['financial']))
            if not body['financial']:bank.db.execute('DELETE FROM profile_features')
        elif action=='clear':
            bank.db.execute('DELETE FROM profile_items');bank.db.execute('DELETE FROM profile_relations')
            bank.db.execute('DELETE FROM profile_provenance');bank.db.execute('DELETE FROM profile_features')
            bank.db.execute('UPDATE profile_settings SET enabled=0,financial=0 WHERE id=1')
        elif action=='delete':
            if not isinstance(body['id'],str):raise BankError('请选择画像条目。')
            bank.db.execute('DELETE FROM profile_items WHERE id=?',(body['id'],));bank.db.execute('DELETE FROM profile_relations WHERE item=?',(body['id'],))
        else:
            if not s['enabled']:raise BankError('请先开启长期画像。')
            origin={'source':'user_form','status':'confirmed','observed_at':now().isoformat()}
            if action=='accept':
                r=bank.db.execute('SELECT * FROM profile_candidates WHERE id=? AND session=? AND revision=? AND expires>?',(body['candidate'],session,s['revision'],now().isoformat())).fetchone()
                if not r:raise BankError('保存候选已失效，请重新描述偏好。')
                values=json.loads(r['payload']);kind='preference';days=180
                evidence=bank.db.execute('SELECT payload FROM profile_provenance WHERE item=?',(body['candidate'],)).fetchone()
                if evidence:origin=json.loads(evidence[0])
                origin.update(status='confirmed',confirmed_at=now().isoformat())
            elif action=='update_goal':
                if not isinstance(body['id'],str) or not bank.db.execute("SELECT 1 FROM profile_items WHERE id=? AND kind='goal'",(body['id'],)).fetchone():raise BankError('目标不存在，请重新查看。')
                kind='goal';values=body['value'];days=body['days']
            else:kind=body['kind'];values=body['value'];days=body['days']
            validate(kind,values)
            if type(days) is not int or days not in (30,90,180,365):raise BankError('保存期限请选择30、90、180或365天。')
            entries=values.items() if kind=='preference' else [(body['id'] if action=='update_goal' else 'goal-'+secrets.token_hex(8),values)]
            if kind=='goal' and action!='update_goal' and bank.db.execute("SELECT COUNT(*) FROM profile_items WHERE kind='goal'").fetchone()[0]>=10:raise BankError('最多保存10个目标，请先整理已有目标。')
            for key,value in entries:
                payload={key:value} if kind=='preference' else value
                bank.db.execute('INSERT OR REPLACE INTO profile_items VALUES(?,?,?,?,?)',(key,kind,dumps(payload),now().isoformat(),(now()+timedelta(days=days)).isoformat()))
                item_origin={**origin,'evidence':{key:origin.get('evidence',{}).get(key,'用户确认保存')}}
                bank.db.execute('INSERT OR REPLACE INTO profile_provenance VALUES(?,?)',(key,dumps(item_origin)))
                bank.db.execute('INSERT OR REPLACE INTO profile_relations VALUES(?,?,?,?)',('user','确认偏好' if kind=='preference' else '储蓄目标',key,key));changed.append(key)
        invalidate(bank)
        bank.audit('PROFILE_CHANGED',{'action':action,'fields':changed,'revision':settings(bank)['revision']})
        if action=='accept' and resume:
            from wealth_dialogue import advice
            continued=advice(bank,session,{'patch':{**resume.get('explicit_preferences',{}),**values},'guided':True,'offer_memory':False})
            return {**view(bank),**continued}
    return view(bank)


def recall(bank):
    if not active(bank):return {'revision':settings(bank)['revision'],'preferences':{},'goals':[]}
    items=[i for i in rows(bank) if i['expires']>now().isoformat()];prefs={};goals=[]
    for i in items:
        if i['kind']=='preference':prefs.update(i['value'])
        elif i['value']['due']>=now().date().isoformat():goals.append(i['value'])
    return {'revision':settings(bank)['revision'],'preferences':prefs,'goals':goals}


def entry(bank,session,text):
    if not isinstance(text,str):return None
    if re.fullmatch(r'(?:打开|查看)?(?:个性化设置|偏好设置)[。！？?]?',text.strip()):return {**view(bank),'show_personalization_settings':True}
    if re.fullmatch(r'(?:查看|打开|管理|我的)?(?:用户画像|画像与记忆|长期记忆|我的画像|理财偏好)[。！？?]?',text.strip()):return view(bank)
    if re.search(r'(?:你|系统).*(?:记住|保存).*(?:什么|哪些)|(?:查看|看看|删除|清空|忘记|关闭).*(?:画像|长期记忆|保存的偏好)',text):return view(bank)
    if not re.match(r'^(?:请)?(?:帮我)?(?:记住|以后理财|以后推荐|长期保存)',text.strip()):return None
    if not getattr(bank,'profile_allowed',False) or not active(bank):return view(bank)
    if re.search(r'密码|验证码|口令|身份证|卡号|sk-|Bearer',text,re.I):raise BankError('画像不能保存密码、验证码、证件或密钥。')
    from wealth_dialogue import parse_preferences
    values={k:v for k,v in parse_preferences(text).items() if k in LABELS}
    if '流动性' in text or '取钱方便' in text:values['liquidity']='flexible'
    if not values:return {'message':'可以在“我的画像与记忆”中保存取用偏好、生活费预留或储蓄目标。不会自动保存这句话。','query_topic':'user_profile',**{'user_profile':view(bank)['user_profile']}}
    validate('preference',values)
    from profile_learning import candidate
    card=candidate(bank,session,values)
    if not card:return {'message':'这些偏好已保存，或已有待核对的偏好卡片；可继续本次理财对话。','hide_related_questions':True}
    return {'message':'以后也按这个偏好帮你筛选吗？你可以确认保存，或者只在这次使用。','query_topic':'profile_candidate',
            'profile_candidate':card}
