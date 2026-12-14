"""Small killable persistent process pool, polled without blocking the server.

Each process owns its SDK/session. Only bounded JSON commands go over stdin;
atomic result files avoid pipe deadlocks and stale-result/attempt confusion.
"""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid


def stop_process(process):
    if process is None:
        return
    try:
        if process.poll() is None:
            from .. import platform_adapter
            platform_adapter.terminate_owned_process(process)
            process.wait(timeout=10)
    except Exception:
        pass
    try:
        if process.stdin:
            process.stdin.close()
    except Exception:
        pass


@dataclass
class Slot:
    process: object
    key: object = None
    token: str = ''
    started: float = 0
    timeout: float = 60
    read_retries: int = 0


class WorkerPool:
    def __init__(self,lake,root,limit=20,command=None):
        self.lake=Path(lake);self.root=Path(root);self.limit=limit;self.slots=[]
        self.command=command or [sys.executable,'-u','-m','app.data_sources.sync_worker','--worker']
        self.directory=self.lake/'cache/market_sync/worker_results'

    @property
    def pending(self):return {s.key for s in self.slots if s.key is not None}

    @property
    def available(self):return max(0,self.limit-len(self.pending))

    def resize(self,limit):
        self.limit=limit
        for slot in list(reversed(self.slots)):
            if len(self.slots)<=limit:break
            if slot.key is None:stop_process(slot.process);self.slots.remove(slot)

    def submit(self,key,payload,timeout=60):
        if key in self.pending or not self.available:return False
        for slot in list(self.slots):
            if slot.key is None and slot.process.poll() is not None:
                stop_process(slot.process);self.slots.remove(slot)
        slot=next((s for s in self.slots if s.key is None),None)
        if slot is None:
            env={**os.environ,'ARGUS_DATA_LAKE':str(self.lake),'PYTHONIOENCODING':'utf-8',
                 'ARGUS_EMQUANT_UNIVERSE':'configured_symbols',
                 'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
            proc=subprocess.Popen(self.command,cwd=self.root,env=env,stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',
                **__import__('app.platform_adapter', fromlist=['popen_background_kwargs']).popen_background_kwargs())
            slot=Slot(proc);self.slots.append(slot)
        token=uuid.uuid4().hex
        slot.key=key;slot.token=token;slot.started=time.monotonic();slot.timeout=timeout;slot.read_retries=0
        try:
            slot.process.stdin.write(json.dumps({**payload,'result_token':token},ensure_ascii=False)+'\n')
            slot.process.stdin.flush()
        except (OSError,ValueError):
            stop_process(slot.process)  # collect reports the failed attempt once.
        return True

    def collect(self):
        results=[]
        for slot in list(self.slots):
            if slot.key is None:continue
            elapsed=time.monotonic()-slot.started
            path=self.directory/(slot.token+'.json')
            exited=slot.process.poll() is not None
            timeout=elapsed>slot.timeout
            if not path.exists() and not exited and not timeout:continue
            if path.exists():
                try:
                    result=json.loads(path.read_text(encoding='utf-8'))
                    if result.get('result_token')!=slot.token or result.get('status') not in (
                            'SUCCESS','PARTIAL','EMPTY','FAILED','UNSUPPORTED','INTERRUPTED','CANCELLED','IDLE'):
                        raise ValueError('BAD_RESULT')
                except OSError as exc:
                    # On Windows an atomic rename can be briefly visible but
                    # unreadable (sharing/scan contention). Poll again without
                    # reissuing the download; retain the original hard deadline.
                    slot.read_retries+=1
                    if not timeout:continue
                    result={'status':'FAILED','error':'读取工作进程结果超时；原文保留',
                            'read_error_type':type(exc).__name__}
                except (ValueError,AttributeError) as exc:
                    result={'status':'FAILED','error':'工作进程结果无效；原文保留',
                            'read_error_type':type(exc).__name__}
            else:
                result={'status':'FAILED','error':f'请求超时（{slot.timeout:g}秒）；原文保留' if timeout else '工作进程退出；原文保留'}
            if slot.read_retries:result['result_read_retries']=slot.read_retries
            results.append({'key':slot.key,'result':result,'elapsed_seconds':elapsed})
            slot.key=None
            if exited or timeout:
                stop_process(slot.process);self.slots.remove(slot)
        self.resize(self.limit)
        return results

    def cancel(self,keys):
        """Stop only jobs whose exchange session ended; keep other markets alive."""
        for slot in list(self.slots):
            if slot.key in keys:
                stop_process(slot.process);self.slots.remove(slot)

    def close(self):
        completed=self.collect()
        for slot in list(self.slots):
            stop_process(slot.process)
            if slot.key is not None:
                completed.append({'key':slot.key,'elapsed_seconds':time.monotonic()-slot.started,
                    'result':{'status':'INTERRUPTED','error':'更新已停止；原始响应与已提交数据保留'}})
        self.slots.clear()
        return completed
