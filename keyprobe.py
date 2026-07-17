"""Diagnostic: prints every key you press, so we can confirm Input Monitoring
works and see the exact name SF SpeedRun should use for your hotkey.

    ./run.sh --probe     (or:  .venv/bin/python keyprobe.py)

Press keys; press Esc to quit. If NOTHING prints when you press keys, the
terminal lacks Input Monitoring permission (System Settings > Privacy &
Security > Input Monitoring)."""
from pynput import keyboard


def on_press(key):
    name = getattr(key, "name", None) or getattr(key, "char", None) or str(key)
    print(f"pressed: {name!r}", flush=True)
    if key == keyboard.Key.esc:
        print("(esc — quitting)")
        return False


print("Press any keys (Right Option is the one we care about). Esc to quit.")
print("If nothing prints, Input Monitoring permission is missing for this terminal.\n")
with keyboard.Listener(on_press=on_press) as listener:
    listener.join()
