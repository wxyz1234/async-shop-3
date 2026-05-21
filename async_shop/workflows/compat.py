class _NoopTemporalNamespace:
    def defn(self, obj=None, **_kwargs):
        if obj is None:
            return lambda wrapped: wrapped
        return obj

    def run(self, obj):
        return obj

    def signal(self, obj=None, **_kwargs):
        if obj is None:
            return lambda wrapped: wrapped
        return obj

    def query(self, obj=None, **_kwargs):
        if obj is None:
            return lambda wrapped: wrapped
        return obj


try:
    from temporalio import activity, workflow
except ImportError:
    activity = _NoopTemporalNamespace()
    workflow = _NoopTemporalNamespace()
