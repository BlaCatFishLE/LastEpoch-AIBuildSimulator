"""Run: python -m skilltimeline INPUT.json [--out RESULT.json]."""

import argparse
import json
from pathlib import Path
import sys

from . import InputError, simulate


def main():
    if sys.argv[1:2] in (['inspect-le'], ['freeze-le']):
        from .le_bridge import main as bridge_main
        return bridge_main(sys.argv[1:])
    if sys.argv[1:2] == ['serve']:
        from .server import serve
        parser = argparse.ArgumentParser(description='启动 SkillTimeline 本地测试界面')
        parser.add_argument('--port', type=int, default=8871)
        serve(parser.parse_args(sys.argv[2:]).port)
        return 0
    parser = argparse.ArgumentParser(description='技能时间轴与自动释放计算（阶段4）')
    parser.add_argument('input', type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    try:
        result = simulate(json.loads(args.input.read_text(encoding='utf-8-sig')))
        content = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        if args.out:
            args.out.write_text(content, encoding='utf-8')
        else:
            sys.stdout.write(content)
    except (InputError, OSError, ValueError) as exc:
        sys.stderr.write(json.dumps(dict(error=str(exc), field=getattr(exc, 'field', None)), ensure_ascii=False)+'\n')
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
