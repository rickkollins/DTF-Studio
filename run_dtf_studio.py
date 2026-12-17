"""Start DTF Studio 2:  python run_dtf_studio.py [image files...]

--selftest FOLDER [image]  checks a build: RIPs to a file and saves a screenshot. Never prints.
"""
import sys


def selftest(folder, art=None):
    import os
    import time
    import traceback
    lines, ok = [], False
    try:
        from dtfstudio import app as A, engine, spool

        def blocked(*a, **k):
            raise RuntimeError("printing is blocked in the self-test")
        spool.send_raw = spool.send_bytes = blocked
        A.CONFIG = os.path.join(folder, "config.json")
        app = A.make_app()
        w = A.Window()
        w.error = lambda title, text: lines.append(f"ERROR {title}: {text}")
        w.show()
        lines.append(f"printers: {spool.list_printers()}  selected: {w.queue_name}")
        lines.append(f"icon: {not w.windowIcon().isNull()}")
        if art:
            w.import_art([art])
        end = time.time() + 2
        while time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        w.grab().save(os.path.join(folder, "window.png"))
        if art:
            st = engine.rip(w.items, engine.Settings(), 12.0, 6.0, os.path.join(folder, "job.prn"))
            lines.append(f"rip: {st['bytes']} bytes, {st['passes']} passes")
        w.close()
        ok = not any(x.startswith("ERROR") for x in lines)
    except Exception:
        lines.append(traceback.format_exc())
    with open(os.path.join(folder, "report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines + ["PASS" if ok else "FAIL"]))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--selftest":
        sys.exit(selftest(*sys.argv[2:4]))
    from dtfstudio.app import main
    main()