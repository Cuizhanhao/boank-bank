"""Single synthetic demonstration account; browser sessions still isolate tasks."""


class Accounts:
    def __init__(self,path,legacy_bank,legacy_agent):
        self.legacy=(legacy_bank,legacy_agent)
        legacy_bank.profile_allowed=True
        legacy_bank.profile_shared=True

    def resolve(self,sid):
        return (*self.legacy,sid,{'name':'公共演示账户','mode':'single-demo',
                'note':'仅一个共享演示账户，无需登录；请使用虚构资料，办理与验证仍按当前会话核对。'})

    def banks(self):
        return [self.legacy[0]]

    def close(self):
        self.legacy[0].db.close()
