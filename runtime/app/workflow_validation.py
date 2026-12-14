"""Out-of-sample validation stub (simulation offloaded to Data Backend sandbox)."""


def evaluate(config, *_args, **_kwargs):
    from . import remote_backtest
    return remote_backtest.run_remote_sandbox("workflow_validation", parameters=dict(config or {}))
