"""Small local config loader. No shell expansion and no logging of values."""
import os


def load_config(path):
    if not path.exists():
        return
    allowed={'BANK_MODEL_PROVIDER','BANK_MODEL_URL','BANK_MODEL_NAME','BANK_MODEL_KEY'}
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key,separator,value=line.partition('=')
        key=key.strip()
        if not separator or key not in allowed:
            raise ValueError('模型配置文件含未知字段或格式错误。')
        os.environ.setdefault(key,value.strip().strip('"').strip("'"))
