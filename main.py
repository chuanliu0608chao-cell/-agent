# -*- coding: utf-8 -*-
"""打印机排障 Agent - 主入口（普通权限）"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    from ui.main_window import run_app
    run_app()


if __name__ == "__main__":
    main()