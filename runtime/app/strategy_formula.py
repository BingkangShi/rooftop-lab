"""Small causal expression language. AST interpretation only; never eval/exec."""
import ast
import math
import re

FIELDS = {'open', 'high', 'low', 'close', 'volume', 'amount'}
WINDOWS = {'mean', 'std', 'lag', 'rolling_min', 'rolling_max'}
DEFAULT = {'factors': [{'name': 'momentum', 'expression': 'close / lag(close, 20) - 1'}],
           'entry': 'momentum > 0', 'exit': 'momentum < 0', 'rank': 'momentum'}


def parse(text, names):
    if not isinstance(text, str) or not 1 <= len(text) <= 500:
        raise ValueError('每条公式须为1–500字符')
    try:
        tree = ast.parse(text, mode='eval')
    except (SyntaxError, RecursionError):
        raise ValueError('公式语法错误') from None
    if sum(1 for _ in ast.walk(tree)) > 120:
        raise ValueError('公式过长，请拆成几个因子')

    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float, bool):
            if not math.isfinite(n.value) or abs(n.value) > 1e12: raise ValueError('公式常量超出范围')
            return 0
        if isinstance(n, ast.Name) and n.id in names: return names[n.id]
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            return max(visit(n.left), visit(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd, ast.Not)):
            return visit(n.operand)
        if isinstance(n, ast.BoolOp) and isinstance(n.op, (ast.And, ast.Or)):
            return max(map(visit, n.values))
        if isinstance(n, ast.Compare) and all(isinstance(op, (ast.Gt, ast.GtE, ast.Lt, ast.LtE, ast.Eq, ast.NotEq)) for op in n.ops):
            return max(map(visit, [n.left, *n.comparators]))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            if n.func.id == 'abs' and len(n.args) == 1: return visit(n.args[0])
            if n.func.id in WINDOWS and len(n.args) == 2:
                w = n.args[1]
                if not isinstance(w, ast.Constant) or type(w.value) is not int or not 1 <= w.value <= 252:
                    raise ValueError('窗口必须是1–252的正整数；不能引用未来数据')
                return visit(n.args[0]) + w.value
        raise ValueError('公式只支持行情字段、已定义因子、四则运算、比较、and/or/not及滚动函数')
    lookback = visit(tree.body)
    if lookback > 504: raise ValueError('叠加预热窗口不能超过504个交易日')
    return tree.body, lookback


def validate(spec):
    if not isinstance(spec, dict) or set(spec) != {'factors', 'entry', 'exit', 'rank'}:
        raise ValueError('自定义策略需要因子、买入条件、退出条件及排序公式')
    if not isinstance(spec['factors'], list) or not 1 <= len(spec['factors']) <= 12:
        raise ValueError('请定义1–12个因子')
    names = {k: 0 for k in FIELDS}
    maximum = 0
    for f in spec['factors']:
        if not isinstance(f, dict) or set(f) != {'name', 'expression'}:
            raise ValueError('每个因子需要名称和公式')
        name = f['name']
        if not isinstance(name, str) or not re.fullmatch('[a-z][a-z0-9_]{0,29}', name) or name in names | {k:0 for k in WINDOWS | {'abs'}}:
            raise ValueError('因子名须为小写英文字母开头的唯一名称，不能覆盖字段或函数')
        _, maximum0 = parse(f['expression'], names)
        names[name] = maximum0; maximum = max(maximum, maximum0)
    for key in ('entry', 'exit', 'rank'):
        _, lookback = parse(spec[key], names); maximum = max(maximum, lookback)
    return max(62, maximum + 1)


def evaluate(spec, frame):
    import pandas as pd
    import numpy as np
    validate(spec)
    env = {k: frame[k] if k in frame else pd.Series(np.nan, index=frame.index) for k in FIELDS}

    def series(v):
        return v if isinstance(v, pd.Series) else pd.Series(v, index=frame.index)

    def walk(n):
        if isinstance(n, ast.Constant): return series(n.value), series(True)
        if isinstance(n, ast.Name):
            v = env[n.id]; return v, v.notna() & np.isfinite(v)
        if isinstance(n, ast.Call):
            a, valid = walk(n.args[0]); fn = n.func.id
            if fn == 'abs': return a.abs(), valid
            w = n.args[1].value
            if fn == 'lag': return a.shift(w), valid.shift(w, fill_value=False)
            f = {'mean':'mean', 'std':'std', 'rolling_min':'min', 'rolling_max':'max'}[fn]
            return getattr(a.rolling(w), f)(), valid.rolling(w).sum().eq(w)
        if isinstance(n, ast.UnaryOp):
            a, valid = walk(n.operand)
            return (-a if isinstance(n.op, ast.USub) else +a if isinstance(n.op, ast.UAdd) else ~a.astype(bool)), valid
        if isinstance(n, ast.BinOp):
            a, av = walk(n.left); b, bv = walk(n.right)
            with np.errstate(all='ignore'):
                v = a+b if isinstance(n.op, ast.Add) else a-b if isinstance(n.op, ast.Sub) else a*b if isinstance(n.op, ast.Mult) else a/b
            return v, av & bv & np.isfinite(v)
        if isinstance(n, ast.BoolOp):
            pairs = [walk(x) for x in n.values]; v, valid = pairs[0]; v = v.astype(bool)
            for b, bv in pairs[1:]:
                v = v & b.astype(bool) if isinstance(n.op, ast.And) else v | b.astype(bool)
                valid &= bv
            return v, valid
        a, valid = walk(n.left); result = series(True)
        for op, other in zip(n.ops, n.comparators):
            b, bv = walk(other)
            result &= a>b if isinstance(op, ast.Gt) else a>=b if isinstance(op, ast.GtE) else a<b if isinstance(op, ast.Lt) else a<=b if isinstance(op, ast.LtE) else a==b if isinstance(op, ast.Eq) else a!=b
            valid &= bv; a = b
        return result, valid

    names = {k: 0 for k in FIELDS}
    for f in spec['factors']:
        tree, n = parse(f['expression'], names); values, valid = walk(tree)
        env[f['name']] = values.where(valid); names[f['name']] = n
    output = {}
    for k in ('entry', 'exit', 'rank'):
        v, valid = walk(parse(spec[k], names)[0])
        output['custom_'+k] = v.where(valid) if k == 'rank' else v.astype(bool) & valid
        output['valid_'+k] = valid
    output['custom_ready'] = output.pop('valid_entry') & output.pop('valid_exit') & output.pop('valid_rank')
    return pd.DataFrame(output)


def choice(f, held):
    return (bool(f['custom_ready']) and (not bool(f['custom_exit']) if held else bool(f['custom_entry'])),
            float(f['custom_rank']) if f['custom_ready'] else 0.)


def warmup(config):
    return validate(config['custom']) if config['method'] == 'custom_formula' else 81 if config['method'] == 'factor_mix' and len(config['symbols']) == 1 else 62
