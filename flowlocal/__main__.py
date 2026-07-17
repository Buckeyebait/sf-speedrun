import sys
import time


def check():
    """Pipeline sanity check without the menu bar or hotkey: record 3 s, transcribe, print.
    Also triggers the macOS microphone permission prompt on first run."""
    from .cleanup import Cleaner
    from .recorder import Recorder
    from .settings import load_config, load_dictionary
    from .transcriber import Transcriber

    config = load_config()
    print(f"Loading {config['model']} (first run downloads the model)…")
    transcriber = Transcriber(config["model"])
    transcriber.load()
    print("Model ready.")

    recorder = Recorder()
    input("Press Enter, then speak for ~3 seconds… ")
    recorder.start()
    time.sleep(3.0)
    audio = recorder.stop()
    if audio is None:
        print("No audio captured — check the microphone permission for your terminal.")
        sys.exit(1)

    print("Transcribing…")
    started = time.time()
    raw = transcriber.transcribe(audio)
    elapsed = time.time() - started
    cleaned = Cleaner(config["remove_fillers"], load_dictionary()).clean(raw)
    print(f"raw:     {raw}")
    print(f"cleaned: {cleaned}")
    print(f"({elapsed:.2f}s to transcribe)")


def main():
    if "--check" in sys.argv:
        check()
    elif "--probe" in sys.argv:
        import runpy
        from pathlib import Path

        runpy.run_path(str(Path(__file__).resolve().parent.parent / "keyprobe.py"))
    else:
        from .app import SFSpeedRunApp

        SFSpeedRunApp().run()


if __name__ == "__main__":
    main()
