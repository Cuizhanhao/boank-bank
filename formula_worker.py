"""Trusted evaluator: AST whitelist, bounded input/nodes/depth, no eval/exec."""
import ast
from decimal import Decimal, localcontext
import json
import re
import sys


def run(expression):
    if not isinstance(expression,str) or not 1<=len(expression)<=256 or not re.fullmatch(r'[0-9.()+*/\s-]+',expression):
        raise ValueError()
    tree=ast.parse(expression.strip(),mode='eval')
    if len(list(ast.walk(tree)))>64:
        raise ValueError()
    def visit(n,depth=0):
        if depth>16:
            raise ValueError()
        if isinstance(n,ast.Expression):
            return visit(n.body,depth+1)
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):
            token=ast.get_source_segment(expression.strip(),n)
            value=Decimal(token)
        elif isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):
            value=visit(n.operand,depth+1)*(1 if isinstance(n.op,ast.UAdd) else -1)
        elif isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Add,ast.Sub,ast.Mult,ast.Div)):
            a,b=visit(n.left,depth+1),visit(n.right,depth+1)
            if isinstance(n.op,ast.Add): value=a+b
            elif isinstance(n.op,ast.Sub): value=a-b
            elif isinstance(n.op,ast.Mult): value=a*b
            else: value=a/b
        else:
            raise ValueError()
        if not value.is_finite() or abs(value)>Decimal('1e18'):
            raise ValueError()
        return value
    with localcontext() as context:
        context.prec=28
        return str(visit(tree))


if __name__=='__main__':
    try:
        # Load a fixed trusted helper before denying filesystem access. -I hides source imports.
        from pathlib import Path
        import runpy
        limits=runpy.run_path(str(Path(__file__).with_name('sandbox_limits.py')))
        resource_handle=limits['install']()
        def deny_access(event,args):
            if event=='open' or event.startswith(('socket.','subprocess.','os.system','os.exec','os.spawn','os.remove','os.rename','os.mkdir','os.rmdir','ctypes.')):
                raise PermissionError('Worker access denied')
        sys.addaudithook(deny_access)
        data=json.loads(sys.stdin.read(4096))
        print(json.dumps({'value':run(data['expression'])}))
    except Exception:
        print(json.dumps({'error':'rejected'}))
        sys.exit(1)
