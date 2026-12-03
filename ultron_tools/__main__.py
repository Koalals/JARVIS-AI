import argparse, json, sys
from pathlib import Path
from . import find, identify, execute, run_batch, display

def main():
    parser = argparse.ArgumentParser(description='Джарвис / Мастерская')
    parser.add_argument('action', choices=['list', 'run', 'batch', 'gui'])
    parser.add_argument('tool', nargs='?', default='')
    parser.add_argument('value', nargs='?')
    parser.add_argument('--input', type=Path, help='Прочитать UTF-8 из файла')
    args = parser.parse_args()
    if args.action == 'gui':
        import tkinter as tk
        from .panel import show
        root = tk.Tk()
        show(standalone=root)
        root.mainloop()
        return 0
    if args.action == 'list':
        for item in find(args.tool):
            print(item.key + '  ' + item.title)
        return 0
    tool = identify(args.tool)
    raw = args.input.read_text(encoding='utf-8-sig') if args.input else args.value if args.value is not None else sys.stdin.read()
    print(display(run_batch(tool, raw) if args.action == 'batch' else execute(tool, raw)))
    return 0
if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(2)
