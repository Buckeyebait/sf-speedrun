"""SF SpeedRun dashboard UI (PyObjC/AppKit).

Everything in this package runs on the main thread only. No statistics or
persistence logic lives here — views call into flowlocal.store / flowlocal.stats
so the calculations stay testable without AppKit.
"""
