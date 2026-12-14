"""Infrastructure (`infra`), official recommended (`creators`/`data_analysis`/`tools`), and saved strategy skills."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re


def _resolve_catalogue_root() -> Path:
    local_root = Path(__file__).resolve().parents[1]
    if (local_root / 'CLI' / 'skills').is_dir():
        return local_root
    env_bundle = os.environ.get('ARGUS_BUNDLE_RESOURCES_DIR', '').strip()
    if env_bundle and (Path(env_bundle) / 'CLI' / 'skills').is_dir():
        return Path(env_bundle).resolve()
    return local_root


ROOT = _resolve_catalogue_root()


def private_root():
    lake = Path(os.environ.get('ARGUS_DATA_LAKE', ROOT / 'data_lake')).resolve()
    if lake != (ROOT / 'data_lake').resolve():
        return lake / 'skills'
    return ROOT / 'CLI/skills/private'


def skill_roots():
    roots = [
        ('infra', ROOT / 'CLI/skills/infra'),
        ('saved_strategy', private_root()),
    ]
    creators_dir = ROOT / 'CLI/skills/creators'
    if creators_dir.is_dir():
        roots.append(('creator_skill', creators_dir))
    factors_dir = ROOT / 'CLI/skills/factors'
    if factors_dir.is_dir():
        roots.append(('factor_skill', factors_dir))
    da_dir = ROOT / 'CLI/skills/data_analysis'
    if da_dir.is_dir():
        roots.append(('data_analysis_skill', da_dir))
    tools_dir = ROOT / 'CLI/skills/tools'
    if tools_dir.is_dir():
        roots.append(('tool_skill', tools_dir))
    return tuple(roots)


def _find_generated_code_file(skill_dir: Path) -> Path | None:
    for fname in ('generated_strategy.py', 'generated_factor.py', 'generated_analysis.py'):
        cand = skill_dir / fname
        if cand.is_file() and cand.stat().st_size <= 100_000:
            return cand
    return None


def _load_code_verification(skill_dir: Path) -> dict | None:
    ver_path = skill_dir / 'code_verification.json'
    if not ver_path.is_file() or ver_path.stat().st_size > 100_000:
        return None
    try:
        data = json.loads(ver_path.read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _load_manifest(skill_dir: Path) -> dict | None:
    manifest_path = skill_dir / 'manifest.json'
    if not manifest_path.is_file() or manifest_path.stat().st_size > 100_000:
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _frontmatter_fields(md_path: Path) -> dict[str, str]:
    try:
        head = md_path.read_text(encoding='utf-8-sig', errors='replace')[:4000]
    except OSError:
        return {}
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n', head, re.S)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            val = v.strip()
            if not (val.startswith('[') and val.endswith(']')):
                val = val.strip('"').strip("'")
            out[k.strip().lower()] = val
    return out


def list_skills():
    result = []
    for kind, folder in skill_roots():
        if not folder.is_dir():
            continue
        for entry in sorted(folder.glob('*/SKILL.md')):
            sdir = entry.parent
            manifest = _load_manifest(sdir)
            fm = _frontmatter_fields(entry) if manifest is None else {}
            gen_file = _find_generated_code_file(sdir)
            code_ver = _load_code_verification(sdir)
            is_hetero = bool(manifest and manifest.get('paradigm') == 'heterogeneous_skill')
            default_cat = (
                kind if kind in ('factor_skill', 'data_analysis_skill', 'tool_skill')
                else ('strategy_skill' if kind in ('creator_skill', 'saved_strategy') else 'infra_skill')
            )
            skill_cat = str(manifest.get('skill_category') or default_cat) if manifest else str(fm.get('category') or default_cat)
            gen_rel = ''
            if gen_file is not None:
                try:
                    gen_rel = gen_file.resolve().relative_to(ROOT.resolve()).as_posix()
                except Exception:
                    gen_rel = gen_file.name
            item = {
                'name': sdir.name,
                'title': str(manifest.get('title') or sdir.name) if manifest else str(fm.get('title') or sdir.name),
                'description': str(manifest.get('description') or '') if manifest else str(fm.get('description') or ''),
                'kind': kind,
                'skill_category': skill_cat,
                'path': str(entry.resolve()),
                'paradigm': 'heterogeneous_skill' if is_hetero else 'single_skill',
                'unit_count': int(manifest.get('unit_count', 1)) if manifest else 1,
                'architecture': str(manifest.get('architecture', '单文件扁平 Skill (Single Flat SKILL.md)')) if manifest else '单文件扁平 Skill (Single Flat SKILL.md)',
                'creator_id': manifest.get('creator_id') if manifest else None,
                'creator_name': manifest.get('creator_name') if manifest else None,
                'method_id': manifest.get('method_id') if manifest else None,
                'has_generated_code': gen_file is not None,
                'generated_code_path': gen_rel,
                'code_verification': code_ver,
            }
            result.append(item)
    return {'skills': result}


def read_skill(name, *, subskill=None, level=None):
    if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,100}', name):
        raise ValueError('无效的 skill 名称')
    entries = [row for row in list_skills()['skills'] if row['name'] == name]
    if len(entries) != 1:
        raise ValueError('skill 不存在或名称重复；先运行 skills list')
    entry = entries[0]
    path = Path(entry['path'])
    roots = [folder for _, folder in skill_roots()]
    if not any(path.is_relative_to(folder.resolve()) for folder in roots) or path.stat().st_size > 100_000:
        raise ValueError('skill 路径或大小不符合要求')
    content = path.read_text(encoding='utf-8-sig')
    skill_dir = path.parent
    manifest = _load_manifest(skill_dir)
    gen_file = _find_generated_code_file(skill_dir)
    code_ver = _load_code_verification(skill_dir)
    out = {
        **entry,
        'content': content,
        'generated_code': gen_file.read_text(encoding='utf-8-sig') if gen_file is not None else '',
        'code_verification': code_ver,
    }
    if manifest:
        out['manifest'] = manifest
        subskills_dir = skill_dir / 'subskills'
        available_subskills = []
        if subskills_dir.is_dir():
            for sf in sorted(subskills_dir.glob('*.md')):
                if sf.stat().st_size <= 100_000:
                    available_subskills.append({
                        'id': sf.stem,
                        'file': f'subskills/{sf.name}',
                        'level': 'L1' if sf.stem.startswith('L1_') else ('L2' if sf.stem.startswith('L2_') else 'SUB'),
                    })
        out['subskills'] = available_subskills
        op_rel = str(manifest.get('operators_file') or 'operators/strategy_operators.py')
        op_file = (skill_dir / op_rel).resolve()
        if not op_file.is_relative_to(skill_dir.resolve()) or not op_file.is_file():
            op_file = skill_dir / 'operators' / 'strategy_operators.py'
            if not op_file.is_file():
                op_dir = skill_dir / 'operators'
                py_ops = sorted(op_dir.glob('*.py')) if op_dir.is_dir() else []
                if py_ops:
                    op_file = py_ops[0]
        out['has_operators'] = op_file.is_file() or (gen_file is not None)
        if subskill is not None:
            if not isinstance(subskill, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', subskill):
                raise ValueError('无效的子 skill 标识')
            target_sf = (subskills_dir / f'{subskill}.md').resolve()
            if not target_sf.is_relative_to(skill_dir.resolve()) or not target_sf.is_file():
                raise ValueError(f'子 skill 不存在: {subskill}')
            out['selected_subskill'] = {
                'id': subskill,
                'content': target_sf.read_text(encoding='utf-8-sig'),
            }
        if level is not None:
            lvl = str(level).upper()
            if lvl in ('OPERATORS', 'CODE'):
                if gen_file is not None:
                    out['level_view'] = {'level': lvl, 'code': gen_file.read_text(encoding='utf-8-sig')}
                elif op_file.is_file() and op_file.stat().st_size <= 100_000:
                    out['level_view'] = {'level': 'OPERATORS', 'code': op_file.read_text(encoding='utf-8-sig')}
            elif lvl in ('L1', 'L2'):
                matched = []
                for item in available_subskills:
                    if item['level'] == lvl:
                        sf_path = (skill_dir / item['file']).resolve()
                        if sf_path.is_file():
                            matched.append({'id': item['id'], 'content': sf_path.read_text(encoding='utf-8-sig')})
                out['level_view'] = {'level': lvl, 'items': matched}
            elif lvl == 'L0':
                out['level_view'] = {'level': 'L0', 'router': manifest.get('l0_router', {}), 'content': content[:4000]}
    else:
        out['manifest'] = None
        out['subskills'] = []
        out['has_operators'] = gen_file is not None
    return out


def sync_saved(client):
    created = []
    for row in client.call('backtest-workflow/templates')['templates']:
        identifier = row['id']
        if not isinstance(identifier, str) or not re.fullmatch('[a-f0-9]{32}', identifier):
            raise ValueError('服务返回了无效的策略标识')
        revision = row['revision']
        if type(revision) is not int or revision < 1:
            raise ValueError('服务返回了无效的策略版本')
        name = 'rooftop-saved-' + identifier
        description = f"使用已保存策略「{row['name']}」的v{revision}配置做检查与回测，不改变旧版风控。"
        from . import platform_adapter
        _cli_cmd = platform_adapter.cli_wrapper_cmd('rooftop')
        _cli_lang = platform_adapter.cli_code_fence_lang()
        text = f'''---
name: {name}
description: {json.dumps(description, ensure_ascii=False)}
---

# 已保存策略 v{revision}

此 skill 对应策略 `{identifier}`，当前归档状态：{bool(row.get('archived'))}。只导出固定版本，不用现在的默认值覆盖它。

## 导出

``` {_cli_lang}
{_cli_cmd} backtest export --template {identifier} --revision {revision} --output data_lake/user_configs/{name}-v{revision}.json
```

文件已存在时不覆盖。仅在用户要求时调整参数并保留原版。

## 运行

```{_cli_lang}
{_cli_cmd} backtest check data_lake/user_configs/{name}-v{revision}.json
{_cli_cmd} backtest run data_lake/user_configs/{name}-v{revision}.json --wait
```

预检失败报告缺失数据，不擅自下载；超时用返回任务 ID 查询，不换 ID 重复提交。不启用模拟盘或实盘交易。
'''
        folder = private_root() / name
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / 'SKILL.md'
        temp = folder / 'SKILL.md.tmp'
        temp.write_text(text.replace('``` ' + _cli_lang, '```' + _cli_lang), encoding='utf-8')
        temp.replace(target)
        created.append({'name': row['name'], 'revision': revision, 'path': str(target.resolve())})
    index = ['# 私人策略skill', '', '每个入口固定到生成时的策略版本；保存新版本后再次运行skills sync。', '', '## 策略入口', '']
    for row in created:
        path = Path(row['path'])
        label = str(row['name']).replace('\n', ' ').replace('\r', ' ').replace('[', '（').replace(']', '）')
        index.append(f"- [{label} · v{row['revision']}]({path.parent.name}/SKILL.md)")
    private_root().mkdir(parents=True, exist_ok=True)
    (private_root() / 'INDEX.md').write_text('\n'.join(index) + '\n', encoding='utf-8')
    return {'updated': created, 'note': '仅生成私人策略说明；未运行回测或下载数据'}
